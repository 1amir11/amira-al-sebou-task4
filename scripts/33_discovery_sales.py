"""Phase 3, round 2: profit & pricing (H3/H4), concentration (H5), aging (H7), customers (H6), demand (H9).
Reads data/extracted only. Prints the numbers used in docs/03_PROBLEMS.md and writes outputs/33_*.csv.
Product families here are a rough keyword grouping for direction only; proper product cleaning happens in Phase 6.
Run: python scripts/33_discovery_sales.py   (from TASK 4/)
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EX, OUT = ROOT / "data" / "extracted", ROOT / "outputs"
TZ, CUTOFF = "Africa/Cairo", pd.Timestamp("2026-11-21 23:59", tz="Africa/Cairo")


def load(t):
    return pd.read_csv(EX / f"{t}.csv", dtype=str, keep_default_na=False)


inv, it, sp = load("invoices"), load("invoice_items"), load("sales_people")
for c in ["total", "paid_amount", "remaining_amount", "discount_amount"]:
    inv[c] = pd.to_numeric(inv[c])
for c in ["quantity", "unit_sale_price", "unit_cost_price", "line_total"]:
    it[c] = pd.to_numeric(it[c])
inv["ts"] = pd.to_datetime(inv["created_at"], utc=True, format="mixed").dt.tz_convert(TZ)
inv["rep"] = inv["sales_person_id"].map(dict(zip(sp["id"], sp["name"].str.strip())))
L = inv[inv["status"] != "CANCELLED"].copy()
LI = it[it["invoice_id"].isin(L["id"])].copy()
sales = L["total"].sum()
print(f"live invoices {len(L)} | net sales {sales:,.2f} | item revenue {LI['line_total'].sum():,.2f}")

# ---- H3/H4: profit & pricing ----
FAM = {"شنط": "bags", "عرض": "packages", "تل": "tulle", "سبح": "rosaries", "كونكريت": "concrete", "حمص": "filling",
       "ملبس": "filling", "شيكولا": "filling", "شوكل": "filling", "لعب": "toys", "شمع": "candles", "كارت": "cards", "طار": "frames"}
LI["family"] = LI["product_name"].map(lambda n: next((v for k, v in FAM.items() if k in str(n)), "other"))
LI["cost_known"] = LI["unit_cost_price"] > 0          # cost = 0 means unknown (02_DATA U4)
LI["cost_total"] = LI["quantity"] * LI["unit_cost_price"]
k = LI[LI["cost_known"]]
gm = (k["line_total"].sum() - k["cost_total"].sum()) / k["line_total"].sum()
print(f"\nH3: revenue with known cost {k['line_total'].sum():,.0f} = {k['line_total'].sum() / LI['line_total'].sum():.1%} "
      f"| unknown {LI.loc[~LI['cost_known'], 'line_total'].sum():,.0f} | gross margin on known {gm:.1%}")
fam = LI.groupby("family").apply(lambda d: pd.Series({
    "revenue": d["line_total"].sum(), "revenue_cost_known": d.loc[d["cost_known"], "line_total"].sum(),
    "gross_margin_known": (d.loc[d["cost_known"], "line_total"].sum() - d.loc[d["cost_known"], "cost_total"].sum())
    / max(d.loc[d["cost_known"], "line_total"].sum(), 1)}), include_groups=False)
fam["cost_known_share"] = fam["revenue_cost_known"] / fam["revenue"]
fam.sort_values("revenue", ascending=False).round(3).to_csv(OUT / "33_family_margin.csv", encoding="utf-8")
print(fam.sort_values("revenue", ascending=False).round(3).to_string())
bc = LI[LI["unit_sale_price"] < LI["unit_cost_price"]]
print(f"H4: below-cost lines {len(bc)} | loss {(bc['cost_total'] - bc['line_total']).sum():,.0f} EGP")
pl = LI[LI["product_id"] != ""]
st = pl.groupby("product_id")["unit_sale_price"].agg(["size", "median", "min", "max"])
st = st[st["size"] >= 3]
pl = pl.merge(st[["median"]], left_on="product_id", right_index=True)
low = pl[pl["unit_sale_price"] < 0.8 * pl["median"]]
print(f"H4: products sold >=3x {len(st)} | max/min > 1.5: {(st['max'] / st['min'] > 1.5).sum()} "
      f"| lines >20% under own median {len(low)} = {((low['median'] - low['unit_sale_price']) * low['quantity']).sum():,.0f} EGP")
print(f"P9: distinct product_name {LI['product_name'].nunique()} for {len(LI)} lines | manual lines "
      f"{(LI['manual_product'] == 't').sum()} | price review pending {(LI['price_review_status'] == 'pending').sum()}")

# ---- H5: concentration ----
rep = L.groupby("rep").agg(invoices=("id", "size"), sales=("total", "sum"), open=("remaining_amount", "sum"))
rep["share"], rep["open_pct"] = rep["sales"] / sales, rep["open"] / rep["sales"]
rep.round(3).to_csv(OUT / "33_reps.csv", encoding="utf-8")
print("\nH5:\n" + rep.round(3).to_string())
L["day"] = L["ts"].dt.date
print(f"H5: active days {L['day'].nunique()} | days Nour sold {L.loc[L['rep'] == 'Nour', 'day'].nunique()} "
      f"| invoices >=10K: {(L['total'] >= 10000).sum()} = {L.loc[L['total'] >= 10000, 'total'].sum() / sales:.1%} of sales")

# ---- H7: aging (Amir verifies independently in 31_aging_amir.py) ----
op = L[L["remaining_amount"] > 0].copy()
op["age_days"] = (CUTOFF - op["ts"]).dt.days
op["bucket"] = pd.cut(op["age_days"], [-1, 7, 14, 30, 9999], labels=["0-7", "8-14", "15-30", "30+"])
print(f"\nH7: open {len(op)} = {op['remaining_amount'].sum():,.2f}")
print(op.groupby("bucket", observed=False)["remaining_amount"].agg(["size", "sum"]).to_string())

# ---- H6: customers ----
c = L.groupby("customer_id").agg(n=("id", "size"), sales=("total", "sum"), first=("ts", "min"), last=("ts", "max"))
top = c["n"].idxmax()
rp = c[(c["n"] > 1) & (c.index != top)]
o = L[L["customer_id"].isin(rp.index)].sort_values("ts")
o["k"] = o.groupby("customer_id").cumcount()
print(f"\nH6: customers {len(c)} | one-time {(c['n'] == 1).sum()} ({c.loc[c['n'] == 1, 'sales'].sum() / sales:.1%} of sales) "
      f"| repeaters {len(rp)} gap median {(rp['last'] - rp['first']).dt.days.median():.0f} day(s) "
      f"| 1st vs 2nd order median {o.loc[o['k'] == 0, 'total'].median():,.0f} vs {o.loc[o['k'] == 1, 'total'].median():,.0f}")
print(f"H6: customer {top}: {c.loc[top, 'n']} invoices, avg {c.loc[top, 'sales'] / c.loc[top, 'n']:,.0f} EGP "
      f"from {c.loc[top, 'first']:%m-%d} to {c.loc[top, 'last']:%m-%d}")

# ---- H9: demand ----
d = L.set_index("ts")["total"].resample("D").sum()
z = (d - d.mean()) / d.std()
d.rename("sales").to_csv(OUT / "33_daily_sales.csv", encoding="utf-8")
print(f"\nH9: daily mean {d.mean():,.0f} cv {d.std() / d.mean():.2f} | zero days {(d == 0).sum()} "
      f"{d[d == 0].index.day_name().value_counts().to_dict()} | spike days (>2sd) {d[z > 2].round(0).to_dict()}")
LI = LI.merge(L[["id", "ts"]], left_on="invoice_id", right_on="id", suffixes=("", "_inv"))
LI["colour"] = np.where(LI["product_name"].str.contains("لبني|لبنى|ازرق|أزرق"), "boy",
                        np.where(LI["product_name"].str.contains("روز|بينك|وردي"), "girl", "neutral"))
cm = LI[LI["colour"] != "neutral"].pivot_table(index=LI["ts"].dt.strftime("%G-W%V"), columns="colour", values="line_total", aggfunc="sum")
print(f"H9: colour revenue {LI.groupby('colour')['line_total'].sum().round(0).to_dict()} | weekly boy share "
      f"{(cm['boy'] / cm.sum(axis=1)).round(2).to_dict()}")
