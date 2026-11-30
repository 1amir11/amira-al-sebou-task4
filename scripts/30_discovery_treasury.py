"""Phase 3: discovery for the treasury (H1, H2, H8). Reproducible; reads data/extracted only.

Key idea: audit_logs keeps the ORIGINAL amount of every treasury_addition (created + later updates),
while the treasury_additions table holds training-altered amounts. Payments/expenses/partner rows match the audit 100%.

Outputs:
  outputs/30_treasury_additions_true.csv   table amount vs amount recovered from audit, with class
  outputs/30_h1_matches.csv                balance collections matched 1:1 to open invoices (same amount, after invoice)
  outputs/30_money_edits.csv               every money-changing edit/delete/cancel from the audit log
  prints the numbers used in docs/03_PROBLEMS.md
Run: python scripts/30_discovery_treasury.py   (from TASK 4/)
"""
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EX, OUT = ROOT / "data" / "extracted", ROOT / "outputs"


def load(t):
    return pd.read_csv(EX / f"{t}.csv", dtype=str, keep_default_na=False)


def ts(s):
    return pd.to_datetime(s, utc=True, format="mixed")


al, ta, inv = load("audit_logs"), load("treasury_additions"), load("invoices")
pay, exp, pt = load("payments"), load("expenses"), load("partner_transactions")
al["ts"] = ts(al["created_at"])
al = al.sort_values(["ts", "id"])
for df in (ta, pay, exp, pt):
    df["amount"] = pd.to_numeric(df["amount"])
for c in ["total", "paid_amount", "remaining_amount"]:
    inv[c] = pd.to_numeric(inv[c])
inv["ts"] = ts(inv["created_at"])


def replay(entity, created, updated):
    """Final amount per entity id = created amount, then each update's 'after' in time order."""
    v = {}
    for _, x in al[al["entity_type"] == entity].iterrows():
        d = json.loads(x["details"])
        if x["action"] == created and "amount" in d:
            v[x["entity_id"]] = float(d["amount"])
        elif x["action"] == updated and "after" in d and "amount" in d["after"]:
            v[x["entity_id"]] = float(d["after"]["amount"])
    return v


# ---- 1. Which tables were altered? ----
checks = {
    "treasury_additions": (ta, replay("treasury_addition", "treasury_addition_created", "treasury_addition_updated")),
    "expenses": (exp, replay("expense", "expense_created", "expense_updated")),
    "partner_transactions": (pt, replay("partner_transaction", "partner_transaction_created", "partner_transaction_updated")),
}
for name, (df, v) in checks.items():
    aud = df["id"].map(v)
    print(f"{name:22} rows={len(df)} audit_found={aud.notna().sum()} amount_mismatch={(abs(df['amount'] - aud) > 0.01).sum()}")
pa = {str(p["id"]): p["amount"] for d in al.loc[al["action"] == "split_payment_collected", "details"]
      for p in json.loads(d)["payments"]}
aud = pay["id"].map(pa)
print(f"{'payments':22} rows={len(pay)} audit_found={aud.notna().sum()} amount_mismatch={(abs(pay['amount'] - aud) > 0.01).sum()}")

# ---- 2. Recover true treasury amounts + classify by reason ----
ta["true_amount"] = ta["id"].map(checks["treasury_additions"][1])


def ta_class(s):
    if re.search("رصيد اول", s):
        return "opening_balance"
    if re.search("غير مسجل", s):
        return "collection_off_system_invoice"
    if re.search(r"دعم|سلف|مصنع|تحويل من|من حساب (?!اوردر)", s):
        return "owner_funding_or_transfer"
    if re.search("زياد|زيادة", s):
        return "cash_overage"
    if re.search("باقي|بافي|تحصيل|تحصل|سداد|اورد|فاتور|بواليس|تزويد", s):
        return "order_balance_collection"
    return "small_sale_off_invoice"


ta["class"] = (ta["reason"] + " " + ta["notes"]).map(ta_class)
ta["mentions_online"] = (ta["reason"] + " " + ta["notes"]).str.contains("اون ?لاين|انستا")
ta[["id", "created_at", "class", "mentions_online", "amount", "true_amount", "reason"]].to_csv(
    OUT / "30_treasury_additions_true.csv", index=False, encoding="utf-8")
print(f"\ntreasury_additions: table sum {ta['amount'].sum():,.2f} | recovered sum {ta['true_amount'].sum():,.2f}")
print(ta.groupby("class")["true_amount"].agg(["size", "sum"]).to_string())

# ---- 3. H1: do balance collections settle open invoices? ----
live = inv["status"] != "CANCELLED"
op = inv[live & (inv["remaining_amount"] > 0)].copy()
col = ta[ta["class"] == "order_balance_collection"].copy()
col["ts"] = ts(col["created_at"])
used, res = set(), []
for _, c in col.sort_values("ts").iterrows():
    cand = op[(abs(op["remaining_amount"] - c["true_amount"]) < 0.5) & (op["ts"] <= c["ts"]) & (~op["id"].isin(used))]
    if len(cand):
        b = cand.sort_values("ts", ascending=False).iloc[0]
        used.add(b["id"])
        res.append({"ta_id": c["id"], "invoice_id": b["id"], "amount": c["true_amount"], "days_after": (c["ts"] - b["ts"]).days})
m = pd.DataFrame(res, columns=["ta_id", "invoice_id", "amount", "days_after"])
m.to_csv(OUT / "30_h1_matches.csv", index=False)
rng = np.random.default_rng(0)
ctrl = [sum(any(abs(op["remaining_amount"] - v) < 0.5) for v in np.round(col["true_amount"].values * rng.uniform(0.9, 1.1, len(col)) / 50) * 50)
        for _ in range(20)]
print(f"\nH1: open invoices {len(op)} = {op['remaining_amount'].sum():,.2f} | collections {len(col)} = {col['true_amount'].sum():,.2f}")
print(f"H1: exact 1:1 matches {len(m)} = {m['amount'].sum():,.2f} EGP vs chance control {np.mean(ctrl):.1f}")

# ---- 4. H2: money-changing edits / deletes ----
acts = ["treasury_addition_deleted", "treasury_addition_updated", "payment_deleted", "payment_updated", "expense_deleted",
        "expense_updated", "partner_transaction_deleted", "partner_transaction_updated", "invoice_deleted", "invoice_cancelled"]
rows = []
for _, x in al[al["action"].isin(acts)].iterrows():
    d = json.loads(x["details"])
    if x["action"].endswith("updated") and "before" in d:
        delta = float(d["after"].get("amount") or 0) - float(d["before"].get("amount") or 0)
    else:
        delta = float(d.get("amount", d.get("total", d.get("paid_amount", 0))) or 0)
    rows.append({"action": x["action"], "user_id": x["user_id"], "at": x["created_at"], "egp": delta,
                 "reason": d.get("reason", "") if isinstance(d.get("reason", ""), str) else ""})
E = pd.DataFrame(rows)
E.to_csv(OUT / "30_money_edits.csv", index=False, encoding="utf-8")
moved = E[(E["egp"] != 0)]
print(f"\nH2: money-changing edits/deletes/cancels = {len(moved)} | by user: {moved['user_id'].value_counts().to_dict()}")
print(E.groupby("action")["egp"].agg(n="size", egp=lambda s: s.abs().sum()).to_string())
print(f"H2: approval_requests rows = {len(load('approval_requests'))} (business rule max_refund_without_approval exists)")
ov = ta[ta["class"] == "cash_overage"]["true_amount"]
short = exp[exp["reason"].str.contains("عجز")]["amount"]
print(f"H2: cash overages {len(ov)} = {ov.sum():,.2f} | shortfalls (expenses 'عجز') {len(short)} = {short.sum():,.2f}")
inflow, outflow = pay["amount"].sum() + ta["true_amount"].sum(), exp["amount"].sum() + pt["amount"].sum()
print(f"H2: book balance = IN {inflow:,.2f} - OUT {outflow:,.2f} = {inflow - outflow:,.2f} "
      f"(of which non-cash payments {pay.loc[pay['method'] != 'cash', 'amount'].sum():,.2f})")
can = inv[(inv["status"] == "CANCELLED") & (inv["paid_amount"] > 0)]
print(f"H2: cancelled invoices with money kept {len(can)} = {can['paid_amount'].sum():,.2f}")
