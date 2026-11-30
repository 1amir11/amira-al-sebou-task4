"""Second path for the App 2 / 3 / 5 numbers: recompute them with plain SQL + pure Python (no pandas)
straight from the trusted layer, and compare with what 60_build_dashboard.py wrote to dashboard/src/data.json.

Run after 60:  python scripts/61_verify_dashboard.py   (from TASK 4/)  -> outputs/61_dashboard_verification.csv
"""
import csv
import json
import sqlite3
import statistics as st
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
db = sqlite3.connect(ROOT / "data" / "trusted" / "amira_trusted.sqlite")
D = json.loads((ROOT / "dashboard" / "src" / "data.json").read_text(encoding="utf-8"))


def one(sql):
    return db.execute(sql).fetchone()[0]


def num(s):  # "46%" / "4.0" / "0.91" -> float
    return float(str(s).replace("%", "").replace(",", ""))


# ---- App 2
cov = one("SELECT SUM(CASE WHEN cost_known=1 THEN line_total ELSE 0 END) / SUM(line_total) FROM clean_invoice_items WHERE is_live=1")
gm = one("SELECT SUM(line_total - cost_total) / SUM(line_total) FROM clean_invoice_items WHERE is_live=1 AND cost_known=1")
below = one("SELECT COUNT(*) FROM clean_invoice_items WHERE is_live=1 AND unit_cost_clean IS NOT NULL AND unit_sale_price < unit_cost_clean")
by_pid = defaultdict(list)
for pid, price, qty in db.execute("SELECT product_id, unit_sale_price, quantity FROM clean_invoice_items "
                                  "WHERE is_live=1 AND product_id IS NOT NULL AND product_id <> ''"):
    by_pid[pid].append((price, qty))
low_n, low_gap = 0, 0.0
for rows in by_pid.values():
    if len(rows) >= 3:
        med = st.median(p for p, _ in rows)
        for p, qn in rows:
            if p < 0.8 * med:
                low_n, low_gap = low_n + 1, low_gap + (med - p) * qn
cat = one("SELECT SUM(CAST(cost_price AS REAL) > CAST(sale_price AS REAL)) + SUM(CAST(sale_price AS REAL) <= 0) FROM staging_products")

# ---- App 3
phones = one("SELECT COUNT(*) FROM clean_customers WHERE phone IS NOT NULL AND LENGTH(TRIM(phone)) >= 8")
inv = {i: (t, datetime.fromisoformat(ts[:19])) for i, t, ts in db.execute("SELECT id, total, ts_local FROM clean_invoices WHERE is_live=1")}
pays = defaultdict(list)
for i, a, ts in db.execute("SELECT invoice_id, amount, ts_local FROM clean_payments ORDER BY ts_local"):
    if i in inv:
        pays[i].append((datetime.fromisoformat(ts[:19]), a))
dep, sett = [], []
for i, ps in pays.items():
    if len(ps) < 2:
        continue
    total, t0 = inv[i]
    dep.append(min(ps[0][1] / total, 1))
    run = 0
    for when, a in ps:
        run += a
        if run >= total - 0.01:
            sett.append((when - t0).total_seconds() / 86400)
            break

# ---- App 5
days = {}
d0, d1 = date(2026, 10, 9), date(2026, 11, 21)
for k in range((d1 - d0).days + 1):
    days[d0 + timedelta(k)] = 0.0
for dy, tot in db.execute("SELECT day, SUM(total) FROM clean_invoices WHERE is_live=1 GROUP BY day"):
    days[date.fromisoformat(dy)] = tot
vals = list(days.values())
cv = st.stdev(vals) / st.mean(vals)
spikes = sum(v > st.mean(vals) + 2 * st.stdev(vals) for v in vals)
wk = lambda a: sum(days[a + timedelta(k)] for k in range(7))
fc = (wk(date(2026, 11, 6)) + wk(date(2026, 11, 13))) / 2      # chosen method: average of the last 2 full blocks

P, U, F = D["pricing"], D["customers"], D["forecast"]
checks = [  # (name, dashboard value, second-path value, tolerance)
    ("cost_coverage_pct", num(P["kpis"][0]["raw"]), round(cov * 100), 0),
    ("gross_margin_known_pct", num(P["kpis"][1]["raw"]), round(gm * 100), 0),
    ("lines_20pct_under_median", P["kpis"][2]["value"], low_n, 0),
    ("egp_under_median", P["guard"][1]["egp"], round(low_gap, 2), 0.01),
    ("lines_below_cost", P["guard"][2]["n"], below, 0),
    ("catalog_problems", P["kpis"][3]["value"], cat, 0),
    ("customers_usable_phone", U["phones"]["with_phone"], phones, 0),
    ("deposit_median_pct", num(U["kpis"][1]["raw"]), round(st.median(dep) * 100), 0),
    ("settle_days_median", num(U["kpis"][2]["raw"]), round(st.median(sett), 1), 0.05),
    ("daily_cv", num(F["kpis"][2]["raw"]), round(cv, 2), 0),
    ("spike_days", len(F["spikes"]), spikes, 0),
    ("forecast_next_7d", F["kpis"][0]["value"], round(fc, 2), 0.01),
]
# ---- fact tables behind the live filters must add back to the trusted layer
X = D["facts"]
fam_sql = dict(db.execute("SELECT family, SUM(line_total) FROM clean_invoice_items WHERE is_live=1 GROUP BY family").fetchall())
bag_facts = sum(r[4] for r in X["items"] if r[2] == "bag")
checks += [
    ("facts_invoice_total", sum(r[3] for r in X["inv"]), one("SELECT ROUND(SUM(total), 2) FROM clean_invoices WHERE is_live=1"), 0.01),
    ("facts_open_balance", sum(r[4] for r in X["inv"]), one("SELECT ROUND(SUM(open_balance), 2) FROM clean_invoices WHERE is_live=1 AND open_balance > 0.005"), 0.01),
    ("facts_item_revenue", sum(r[4] for r in X["items"]), one("SELECT ROUND(SUM(line_total), 2) FROM clean_invoice_items WHERE is_live=1"), 0.01),
    ("facts_bag_revenue", bag_facts, round(fam_sql["bag"], 2), 0.01),
    ("facts_off_invoice", sum(r[1] for r in X["off"]),
     one("SELECT ROUND(SUM(amount), 2) FROM clean_treasury_additions WHERE is_off_invoice_collection=1"), 0.01),
    ("facts_nour_nov8_21", sum(r[3] for r in X["inv"] if r[2] == "Nour" and "2026-11-08" <= r[1] <= "2026-11-21"),
     one("SELECT SUM(total) FROM clean_invoices WHERE is_live=1 AND rep='Nour' AND day BETWEEN '2026-11-08' AND '2026-11-21'"), 0.01),
]
# ---- App 3 RFM: occasions rebuilt with a plain loop (orders > 7 days apart = new occasion), counter account excluded
counter = one("SELECT customer_id FROM clean_invoices WHERE is_live=1 GROUP BY customer_id ORDER BY COUNT(*) DESC LIMIT 1")
cust = defaultdict(list)
for cid, ts, total, ob in db.execute("SELECT customer_id, ts_local, total, open_balance FROM clean_invoices "
                                     "WHERE is_live=1 AND customer_id <> ? ORDER BY customer_id, ts_local", (counter,)):
    cust[cid].append((datetime.fromisoformat(ts[:19]), total, ob))
as_of = datetime(2026, 11, 22)
prof = {}
for cid, orders in cust.items():
    occs = 1 + sum((b[0] - a[0]).total_seconds() / 86400 > 7 for a, b in zip(orders, orders[1:]))
    prof[cid] = {"F": occs, "M": sum(o[1] for o in orders), "open": sum(o[2] for o in orders),
                 "R": (as_of - orders[-1][0]).total_seconds() / 86400}
RF = D["customers"]["rfm"]
seg = {s["segment"]: s for s in RF["segments"]}
owes = [p for p in prof.values() if p["open"] > 0.005]
rest = [p for p in prof.values() if p["open"] <= 0.005 and p["F"] < 2]
big_recent = [p for p in rest if p["M"] > RF["m_hi"] and p["R"] <= 14]
checks += [
    ("rfm_customers", RF["customers"], len(prof), 0),
    ("rfm_one_occasion_pct", round(100 * RF["one_occasion_share"], 1), round(100 * sum(p["F"] == 1 for p in prof.values()) / len(prof), 1), 0.05),
    ("rfm_owes_customers", seg["Owes a balance"]["n"], len(owes), 0),
    ("rfm_owes_egp", seg["Owes a balance"]["open"], round(sum(p["open"] for p in owes), 2), 0.01),
    ("rfm_big_recent", seg[f"Big occasion (> {RF['m_hi']:,.0f}), last 14 days"]["n"], len(big_recent), 0),
    ("rfm_segments_sum", sum(s["n"] for s in RF["segments"]), len(prof), 0),
]
rows, ok = [], 0
for name, got, exp, tol in checks:
    m = abs(float(got) - float(exp)) <= tol + 1e-9
    ok += m
    rows.append({"check": name, "dashboard": got, "second_path": exp, "match": m})
    print(f"{'OK ' if m else 'XX '} {name:26} dashboard={got} second_path={exp}")
with open(ROOT / "outputs" / "61_dashboard_verification.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(f"\n{ok}/{len(rows)} dashboard checks pass")
