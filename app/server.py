"""Amira Al Sebou: the one dashboard (delivery/dashboard.html) + its work queues, served locally.

    python app/server.py                    ->  http://127.0.0.1:8765
    python app/server.py set-pin owner      ->  set (or change) a role's PIN: owner | admin | online_rep

Opened as a plain file (double-click) the dashboard is read-only analysis. Opened through this server, you sign in
with your role's PIN, and every page that role may open also shows its problem's work queue live from PostgreSQL, and a decision on a row is written to the `ops` schema
(append-only: who + when; the latest row per item counts). n8n reads the same `ops` tables (workflow 1 sends the
requested reminders and marks them sent).

Only Python's standard library + psycopg2. Binds to 127.0.0.1 only. Connection from the libpq environment
variables (PGHOST, PGUSER, PGPASSWORD, PGDATABASE; default database `amira`): no password in this file.
Writes only to ops.*; public.*, clean.* and mart.* are never written.
"""
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
import time
from datetime import date, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "delivery" / "dashboard.html"
PORT = int(os.getenv("PORT", "8765"))

# Who sees and does what (segregation of duties; P3 found one user making 89% of money edits with no review).
# A proposal to confirm with the owner (hypothesis). This is the only place to change it: the server filters the data
# and refuses decisions by it, and the page reads the signed-in role's entry from /api/state. `see`: page -> the views that role gets ("work" = the queue, "analysis" = the evidence).
# `do`: decision keys, "kind" or "kind:decision".
ALL_DECISIONS = {"collected", "remind", "promised", "dispute", "reopen", "cost", "name:same", "name:different",
                 "edit:approve", "edit:reject", "edit:ask",
                 "offinvoice:link_invoice", "offinvoice:needs_invoice", "offinvoice:not_a_sale"}
ROLES = {
    "owner": {  # sees everything; the only one who reviews money edits and says money is "not a sale"
        "see": {p: ["work", "analysis"] for p in ("exec", "pricing", "customer", "treasury", "forecast", "quality", "log")},
        "do": sorted(ALL_DECISIONS),
    },
    "admin": {  # runs the daily work; never reviews the money edits (most of them are the admin's own)
        "see": {"exec": ["work"], "pricing": ["work", "analysis"], "customer": ["work", "analysis"], "treasury": ["work"],
                "forecast": ["work", "analysis"], "quality": ["work", "analysis"], "log": ["work"]},
        "do": sorted(ALL_DECISIONS - {"edit:approve", "edit:reject", "edit:ask", "offinvoice:not_a_sale"}),
    },
    "online_rep": {  # follows up with customers; cash is closed by the admin or the owner
        "see": {"customer": ["work"]},
        "do": ["remind", "promised", "dispute"],
    },
}

READS = {
    "scoreboard": "SELECT * FROM ops.v_scoreboard",
    "coverage": "SELECT * FROM ops.v_cost_coverage",
    "collection": """SELECT invoice_id, number, customer_name, rep, age_days, open_balance, stage, status, last_action,
                            promised_date, reminder_sent_at FROM ops.v_collection_queue WHERE status <> 'closed'
                     ORDER BY CASE stage WHEN 'call' THEN 0 WHEN 'day7' THEN 1 WHEN 'day3' THEN 2 ELSE 3 END, open_balance DESC""",
    "costs": "SELECT canonical_name, family, lines, revenue, median_price FROM ops.v_cost_queue ORDER BY revenue DESC",
    "edits": """SELECT audit_id, action, user_id, created_at, egp, reason, is_removal, decision FROM ops.v_edit_queue
                WHERE decision IS NULL OR decision = 'ask' ORDER BY is_removal DESC, abs(egp) DESC""",
    "offinvoice": """SELECT treasury_addition_id, day_local, amount, method, reason, notes, suggested_invoice_id
                     FROM ops.v_offinvoice_queue WHERE decision IS NULL ORDER BY amount DESC""",
    "names": """SELECT product_name, closest_canonical, cosine, n_lines FROM ops.v_name_queue
                WHERE decision IS NULL ORDER BY n_lines DESC, cosine DESC""",
    # P11: bag quantities per full 7-day block (9 Oct + 7n), colour from the item name; the plan is computed in the page
    "bags": """SELECT ((i.day_local - DATE '2026-10-09') / 7) AS wk, MIN(i.day_local) AS week_start,
                      SUM(ii.quantity) FILTER (WHERE ii.family = 'bag') AS bags,
                      SUM(ii.quantity) FILTER (WHERE ii.family = 'bag' AND ii.colours LIKE '%babyblue%' AND ii.colours NOT LIKE '%rose%') AS boy,
                      SUM(ii.quantity) FILTER (WHERE ii.family = 'bag' AND ii.colours LIKE '%rose%' AND ii.colours NOT LIKE '%babyblue%') AS girl
               FROM clean.invoice_items ii JOIN clean.invoices i ON i.id = ii.invoice_id AND i.is_live
               WHERE i.day_local < DATE '2026-11-20' GROUP BY 1 ORDER BY 1""",
    "log": """SELECT * FROM (
                SELECT created_at, actor, 'collection' AS area, 'invoice ' || invoice_id AS item, action AS decision,
                       executed_at AS done FROM ops.collection_actions
                UNION ALL SELECT created_at, actor, 'cost', canonical_name, unit_cost::text, NULL FROM ops.product_costs
                UNION ALL SELECT created_at, actor, 'edits', 'audit ' || audit_id, decision, NULL FROM ops.edit_reviews
                UNION ALL SELECT created_at, actor, 'offinvoice', 'treasury ' || treasury_addition_id, decision, NULL
                          FROM ops.offinvoice_resolutions
                UNION ALL SELECT created_at, actor, 'names', product_name, decision, NULL FROM ops.name_reviews
              ) x ORDER BY created_at DESC LIMIT 300""",
}

# kind -> (SQL, required fields). Every value is passed as a parameter, never formatted into the SQL.
WRITES = {
    "collected": ("INSERT INTO ops.collection_actions(invoice_id, action, actor) VALUES (%(invoice_id)s,'collected',%(actor)s)", ["invoice_id"]),
    "remind": ("INSERT INTO ops.collection_actions(invoice_id, action, actor) VALUES (%(invoice_id)s,'remind',%(actor)s)", ["invoice_id"]),
    "promised": ("INSERT INTO ops.collection_actions(invoice_id, action, promised_date, actor) VALUES (%(invoice_id)s,'promised',%(promised_date)s,%(actor)s)", ["invoice_id", "promised_date"]),
    "dispute": ("INSERT INTO ops.collection_actions(invoice_id, action, actor) VALUES (%(invoice_id)s,'dispute',%(actor)s)", ["invoice_id"]),
    "reopen": ("INSERT INTO ops.collection_actions(invoice_id, action, actor) VALUES (%(invoice_id)s,'reopen',%(actor)s)", ["invoice_id"]),
    "cost": ("INSERT INTO ops.product_costs(canonical_name, unit_cost, actor) VALUES (%(canonical_name)s,%(unit_cost)s,%(actor)s)", ["canonical_name", "unit_cost"]),
    "edit": ("INSERT INTO ops.edit_reviews(audit_id, decision, actor) VALUES (%(audit_id)s,%(decision)s,%(actor)s)", ["audit_id", "decision"]),
    "offinvoice": ("INSERT INTO ops.offinvoice_resolutions(treasury_addition_id, decision, invoice_id, actor) VALUES (%(treasury_addition_id)s,%(decision)s,%(invoice_id)s,%(actor)s)", ["treasury_addition_id", "decision"]),
    "name": ("INSERT INTO ops.name_reviews(product_name, decision, actor) VALUES (%(product_name)s,%(decision)s,%(actor)s)", ["product_name", "decision"]),
}


class Refused(ValueError):
    """A decision the server will not save; `code` lets the page say it in the reader's language."""
    def __init__(self, code, detail=""):
        super().__init__(detail or code)
        self.code = code


def connect():
    return psycopg2.connect(dbname=os.getenv("PGDATABASE", "amira"))


def plain(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


# What each piece of /api/state is for: a role only receives the pieces it can see or act on.
NEEDS = {
    "collection": lambda r: bool({"collected", "remind", "promised"} & set(r["do"])),
    "costs": lambda r: "cost" in r["do"],
    "coverage": lambda r: "cost" in r["do"],
    "edits": lambda r: "edit:approve" in r["do"],
    "offinvoice": lambda r: "offinvoice:needs_invoice" in r["do"],
    "names": lambda r: "name:same" in r["do"],
    "bags": lambda r: "forecast" in r["see"],
    "log": lambda r: "log" in r["see"],
    "scoreboard": lambda r: True,
}
# the problem behind each counter, so a role sees only its own counters (the Executive page shows all five)
SCORE = {"P5": "collection", "P8": "costs", "P3": "edits", "P2": "offinvoice", "P9": "names"}


def state(role):
    r = ROLES[role]
    out = {}
    with connect() as c, c.cursor() as cur:
        for key, sql in READS.items():
            if not NEEDS[key](r):
                continue
            cur.execute(sql)
            cols = [d[0] for d in cur.description]
            out[key] = [{k: plain(v) for k, v in zip(cols, row)} for row in cur.fetchall()]
    if "coverage" in out:
        out["coverage"] = out["coverage"][0]
    if "exec" not in r["see"]:
        out["scoreboard"] = [x for x in out["scoreboard"] if NEEDS[SCORE[x["problem"]]](r)]
    out["me"] = role
    out["roles"] = {role: r}
    return out


# ---------------------------------------------------------------- sign-in: one PIN per role
# Stored only as a salted PBKDF2 hash in app_auth.role_pins (own schema, outside what n8n can read).
# A sign-in gives a random session token kept in memory (a restart signs everyone out), valid for 12 hours.
# 5 wrong PINs in a row lock that role for 60 seconds.
SESSIONS, FAILS = {}, {}
SESSION_HOURS, MAX_FAILS, LOCK_SECONDS = 12, 5, 60


def pin_hash(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 200_000)


def set_pin(role, pin):
    if role not in ROLES:
        raise SystemExit("role must be one of " + ", ".join(ROLES))
    if not (pin.isdigit() and 4 <= len(pin) <= 8):
        raise SystemExit("the PIN must be 4 to 8 digits")
    salt = secrets.token_bytes(16)
    with connect() as c, c.cursor() as cur:
        cur.execute("""INSERT INTO app_auth.role_pins(role, salt, pin_hash) VALUES (%s, %s, %s)
                       ON CONFLICT (role) DO UPDATE SET salt = EXCLUDED.salt, pin_hash = EXCLUDED.pin_hash, set_at = now()""",
                    (role, salt, pin_hash(pin, salt)))


def login(body):
    role, pin = body.get("role"), str(body.get("pin") or "")
    if role not in ROLES:
        raise Refused("bad_request", "unknown role")
    now = time.time()
    fails, until = FAILS.get(role, (0, 0))
    if until > now:
        raise Refused("locked", f"too many wrong PINs, wait {int(until - now) + 1} s")
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT salt, pin_hash FROM app_auth.role_pins WHERE role = %s", (role,))
        row = cur.fetchone()
    if not row:
        raise Refused("no_pin", f"no PIN set for {role}: python app/server.py set-pin {role}")
    if not hmac.compare_digest(bytes(row[1]), pin_hash(pin, bytes(row[0]))):
        fails += 1
        FAILS[role] = (0, now + LOCK_SECONDS) if fails >= MAX_FAILS else (fails, 0)
        raise Refused("wrong_pin", "wrong PIN")
    FAILS.pop(role, None)
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = (role, now + SESSION_HOURS * 3600)
    return token, role


def session_role(headers):
    token = headers.get("X-Session", "")
    hit = SESSIONS.get(token)
    if not hit or hit[1] < time.time():
        SESSIONS.pop(token, None)
        return None
    return hit[0]


def decide(body, actor):
    kind = body.get("kind")
    if kind not in WRITES:
        raise Refused("bad_request", f"unknown decision kind: {kind}")
    sql, need = WRITES[kind]
    missing = [f for f in need if body.get(f) in (None, "")]
    if missing:
        raise Refused("missing", f"missing: {', '.join(missing)}")
    key = f"{kind}:{body.get('decision')}" if kind in ("edit", "offinvoice", "name") else kind
    if key not in ROLES[actor]["do"]:
        raise Refused("not_allowed", f"{actor} may not do {key}")
    params = {"invoice_id": None, **body, "actor": actor}  # who decided = the signed-in role, never the request body
    with connect() as c, c.cursor() as cur:
        if kind == "offinvoice" and body["decision"] == "link_invoice":
            cur.execute("SELECT 1 FROM clean.invoices WHERE id = %s AND is_live", (body.get("invoice_id"),))
            if not cur.fetchone():
                raise Refused("no_invoice", f"no live invoice with id {body.get('invoice_id')}")
        cur.execute(sql, params)  # the `with connect()` block commits, or rolls back on any error


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html", "/dashboard.html"):
            return self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if path == "/api/state":
            role = session_role(self.headers)
            if not role:
                return self.send(401, {"code": "signin", "error": "sign in first"})
            try:
                return self.send(200, state(role))
            except Exception as e:  # database down: the page stays read-only and says why
                return self.send(503, {"error": str(e)})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        try:
            if self.path == "/api/login":
                token, role = login(self.body())
                return self.send(200, {"token": token, **state(role)})
            if self.path == "/api/logout":
                SESSIONS.pop(self.headers.get("X-Session", ""), None)
                return self.send(200, {"ok": True})
            if self.path != "/api/decide":
                return self.send(404, {"error": "not found"})
            role = session_role(self.headers)
            if not role:
                return self.send(401, {"code": "signin", "error": "sign in first"})
            decide(self.body(), role)
            self.send(200, state(role))
        except Refused as e:
            self.send(400, {"code": e.code, "error": str(e)})
        except (ValueError, psycopg2.Error) as e:
            self.send(400, {"code": "db", "error": str(e).strip()})

    def log_message(self, fmt, *args):
        if any(p in (args[0] if args else "") for p in ("/api/decide", "/api/login")):
            super().log_message(fmt, *args)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "set-pin":
        # python app/server.py set-pin owner            (asks twice, nothing is echoed)
        # python app/server.py set-pin owner --stdin    (reads the PIN from standard input, for scripts)
        if "--stdin" in sys.argv:
            pin = sys.stdin.readline().strip()
        else:
            pin = getpass.getpass(f"New PIN for {sys.argv[2]}: ")
            if pin != getpass.getpass("Again: "):
                raise SystemExit("the two PINs differ")
        set_pin(sys.argv[2], pin)
        print(f"PIN set for {sys.argv[2]}")
    else:
        print(f"Amira dashboard: http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
