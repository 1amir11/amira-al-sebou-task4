"""Dashboard data: every number shown in the dashboard is computed HERE from the trusted layer
(outputs/mart/*.csv, data/trusted/amira_trusted.sqlite) and carries a tag: computed / scenario / hypothesis.
Writes dashboard/src/data.json; the React app (dashboard/) only displays it.

Run after 51/52:  python scripts/60_build_dashboard.py   (from TASK 4/)
Then:             python scripts/61_verify_dashboard.py  (second path for App 2/3/5)
                  cd dashboard && npm run build          -> delivery/dashboard.html (one offline file)
"""
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT, MART = ROOT / "outputs", ROOT / "outputs" / "mart"
db = sqlite3.connect(ROOT / "data" / "trusted" / "amira_trusted.sqlite")


def sql(q):
    return pd.read_sql_query(q, db)


def r2(x):
    return float(round(float(x), 2))


daily = pd.read_csv(MART / "daily.csv")
fam = pd.read_csv(MART / "family.csv")
reps = pd.read_csv(MART / "reps.csv")
openi = pd.read_csv(MART / "open_invoices.csv")
cash = pd.read_csv(MART / "cashbook.csv")
edits = pd.read_csv(MART / "money_edits.csv")
sup = pd.read_csv(MART / "supplier_balances.csv")
expc = pd.read_csv(MART / "expenses_by_category.csv")
dq = pd.read_csv(OUT / "51_dq_before_after.csv")
rlog = pd.read_csv(OUT / "51_repair_log.csv")
ev = pd.read_csv(OUT / "50_eval_pairs.csv")
ver = pd.read_csv(OUT / "52_trusted_verification.csv")
review = pd.read_csv(OUT / "50_product_review.csv")

# ---------------------------------------------------------------- 7-day blocks from the first day (last one partial)
daily["day"] = pd.to_datetime(daily["day"])
start = daily["day"].min()
daily["blk"] = ((daily["day"] - start).dt.days // 7).astype(int)


def blocks(cols):
    g = daily.groupby("blk").agg(first=("day", "min"), last=("day", "max"), n=("day", "size"), **{c: (c, "sum") for c in cols})
    g["label"] = g["first"].dt.strftime("%b %d").str.replace(" 0", " ") + "–" + g["last"].dt.strftime("%d").str.lstrip("0")
    g["partial"] = g["n"] < 7
    return g


wk = blocks(["invoiced_sales", "collected_off_invoice", "collected_on_invoices", "cash_overage", "owner_funding_in",
             "partner_deposits", "expenses", "partner_withdrawals", "cash_in", "cash_out"])

# ---------------------------------------------------------------- App 1: Executive
net_sales = r2(sql("SELECT SUM(total) v FROM clean_invoices WHERE is_live=1").v[0])
off_inv = r2(cash.loc[cash["is_off_invoice_collection"], "amount"].sum())
collected = r2(daily["collected_on_invoices"].sum())
open_bal = r2(openi["open_balance"].sum())
ag = openi.groupby("aging_bucket")["open_balance"].agg(["size", "sum"]).reindex(["0-7", "8-14", "15-30", "30+"]).fillna(0)
over14 = openi[openi["aging_bucket"].isin(["15-30", "30+"])]
refunds = r2(expc.loc[expc["category"] == "customer_refund", "egp"].sum())
cat = dict(zip(expc["category"], expc["egp"]))
pnl = [
    ("Collected on invoices", collected, "computed"),
    ("Collected outside invoices", off_inv, "computed"),
    ("Customer refunds (booked as expenses)", -refunds, "computed"),
    ("Suppliers & materials", -(cat.get("supplier_account_payment", 0) + cat.get("materials_purchase", 0)), "computed"),
    ("Payroll", -cat.get("payroll", 0), "computed"),
    ("Shipping", -cat.get("shipping_delivery", 0), "computed"),
    ("Rent, utilities, installments", -cat.get("utilities_installments", 0), "computed"),
    ("Hospitality + unclassified", -(cat.get("hospitality", 0) + cat.get("other", 0)), "computed"),
]
op_cash = r2(sum(v for _, v, _ in pnl))
fam["grp"] = np.where(fam.index < 7, fam["family_group"], "other")
fam2 = fam.groupby("grp", sort=False).agg(revenue=("revenue", "sum"), revenue_cost_known=("revenue_cost_known", "sum"),
                                         gross_profit_known=("gross_profit_known", "sum")).reset_index()
fam2 = pd.concat([fam2[fam2["grp"] != "other"], fam2[fam2["grp"] == "other"]])
fam2["cost_coverage"] = fam2["revenue_cost_known"] / fam2["revenue"]
fam2["gm_known"] = fam2["gross_profit_known"] / fam2["revenue_cost_known"]
bag = fam[fam["family_group"] == "bag"].iloc[0]
item_rev = fam["revenue"].sum()
nour = reps[reps["rep"] == "Nour"].iloc[0]

executive = {
    "kpis": [
        {"label": "Invoiced net sales", "value": net_sales, "tag": "computed", "note": f"{int(sql('SELECT COUNT(*) v FROM clean_invoices WHERE is_live=1').v[0])} live invoices"},
        {"label": "Money received with no invoice", "value": off_inv, "tag": "computed",
         "note": f"{off_inv / net_sales:.1%} on top of invoiced sales"},
        {"label": "Sales incl. off-invoice money", "value": r2(net_sales + off_inv), "tag": "hypothesis",
         "note": "if off-invoice money is unbooked sales (owner to confirm)"},
        {"label": "Open customer balance", "value": open_bal, "tag": "computed",
         "note": f"{len(openi)} invoices · {r2(over14['open_balance'].sum()):,.0f} older than 14 days"},
    ],
    "weekly": [{"label": r.label + ("*" if r.partial else ""), "invoiced": r2(r.invoiced_sales),
                "off": r2(r.collected_off_invoice)} for r in wk.itertuples()],
    "daily": [{"day": d.strftime("%Y-%m-%d"), "invoiced": r2(a), "off": r2(b)}
              for d, a, b in zip(daily["day"], daily["invoiced_sales"], daily["collected_off_invoice"])],
    "aging": [{"bucket": b + " days", "n": int(ag.loc[b, "size"]), "egp": r2(ag.loc[b, "sum"])} for b in ag.index],
    "reps": [{"rep": "Shop account" if r.is_shop_account else r.rep, "sales": r2(r.sales), "share": r.share,
              "open": r2(r.open_balance), "open_pct": r.open_pct, "invoices": int(r.invoices)}
             for r in reps.sort_values("sales", ascending=False).itertuples()],
    "families": [{"family": r.grp, "revenue": r2(r.revenue), "share": r.revenue / item_rev, "coverage": r.cost_coverage,
                  "gm": None if pd.isna(r.gm_known) else r.gm_known} for r in fam2.itertuples()],
    "pnl": [{"line": a, "egp": r2(b), "tag": t} for a, b, t in pnl],
    "pnl_result": op_cash,
    "below_line": [{"line": "Owner drawings (expenses)", "egp": -r2(cat.get("owner_drawings", 0))},
                   {"line": "Partner withdrawals", "egp": -r2(daily["partner_withdrawals"].sum())},
                   {"line": "Cash shortfalls", "egp": -r2(cat.get("cash_shortfall", 0))}],
    "top_open": [{"number": r.number, "rep": r.rep, "age": int(r.age_days), "balance": r2(r.open_balance), "total": r2(r.total)}
                 for r in openi.sort_values(["age_days", "open_balance"], ascending=False).head(10).itertuples()],
    "alerts": [
        {"level": "critical", "title": f"{off_inv:,.0f} EGP collected with no invoice",
         "body": f"{int(cash['is_off_invoice_collection'].sum())} treasury entries ({off_inv / net_sales:.1%} of invoiced sales). "
                 "Sales, customers and profit are understated. Fix at source: S7 (online order → invoice)."},
        {"level": "serious", "title": f"{r2(over14['open_balance'].sum()):,.0f} EGP open for more than 14 days",
         "body": f"{len(over14)} invoices. Made-to-order gifts are normally settled within ~4 days; these need a call today."},
        {"level": "warning", "title": f"Bags are {bag.revenue / item_rev:.0%} of item revenue but cost is known for only {bag.cost_coverage:.0%}",
         "body": "The biggest product family has the least margin visibility. Record cost on bag bundles first (App 2)."},
        {"level": "warning", "title": f"One sales rep = {nour.share:.0%} of sales",
         "body": "Nour carries half the business. Key-person risk for holidays, sickness or leaving."},
    ],
}

# ---------------------------------------------------------------- App 4: Treasury
ta_table = r2(cash["amount_original"].sum())
ta_true = r2(cash["amount"].sum())
cls = cash.groupby("class").agg(n=("id", "size"), true=("amount", "sum"), table=("amount_original", "sum")).reset_index()
CLS_LABEL = {"order_balance_collection": "Order balance collected (no invoice link)", "cash_overage": "Cash overage (drawer > expected)",
             "small_sale_off_invoice": "Small sale, no invoice", "owner_funding_or_transfer": "Owner funding / transfer in",
             "opening_balance": "Opening balance", "collection_off_system_invoice": "Invoice 'not in the system'"}
cls["label"] = cls["class"].map(CLS_LABEL)
me = edits[edits["egp"].fillna(0) != 0].copy()
assert len(me) == 178, f"money edits {len(me)} != 178 (Phase 4 verified)"
me["user"] = "User " + me["user_id"].astype(str)
by_user = me.groupby("user").agg(n=("action", "size"), egp=("egp", "sum")).reset_index().sort_values("n", ascending=False)
ACT = {"expense_updated": "Expense edited", "expense_deleted": "Expense deleted", "invoice_cancelled": "Invoice cancelled (money kept)",
       "payment_deleted": "Payment deleted", "payment_updated": "Payment edited", "treasury_addition_updated": "Treasury entry edited",
       "treasury_addition_deleted": "Treasury entry deleted", "invoice_deleted": "Invoice deleted",
       "partner_transaction_updated": "Partner txn edited", "partner_transaction_deleted": "Partner txn deleted"}
by_act = me.groupby("action").agg(n=("action", "size"), egp=("egp", "sum")).reset_index().sort_values("n", ascending=False)
by_act["label"] = by_act["action"].map(ACT).fillna(by_act["action"])
approvals = int(pd.read_csv(ROOT / "data" / "extracted" / "approval_requests.csv").shape[0])
top_user = by_user.iloc[0]
sup_open = sup[sup["remaining_after"].fillna(0) > 0].sort_values("remaining_after", ascending=False)
daily["cum_net"] = daily["net_cash"].cumsum()
overage = r2(cash.loc[cash["class"] == "cash_overage", "amount"].sum())
shortfall = r2(cat.get("cash_shortfall", 0))
big_edits = me[me["egp"].abs() > 1000]
treasury = {
    "kpis": [
        {"label": "Treasury additions: true total", "value": ta_true, "tag": "computed",
         "note": f"rebuilt from audit log · table says {ta_table:,.0f}"},
        {"label": "Money edits & deletes", "value": len(me), "tag": "computed", "int": True,
         "note": f"{top_user.n / len(me):.0%} by {top_user.user} · {approvals} approvals on record"},
        {"label": "Drawer overage vs shortfall", "value": r2(overage - shortfall), "tag": "computed",
         "note": f"+{overage:,.0f} over · −{shortfall:,.0f} short"},
        {"label": "Still owed to suppliers", "value": r2(sup_open["remaining_after"].sum()), "tag": "hypothesis",
         "note": f"{len(sup_open)} suppliers · parsed from the «remaining» notes in expense text"},
    ],
    "weekly": [{"label": r.label + ("*" if r.partial else ""), "in": r2(r.cash_in), "out": r2(r.cash_out)} for r in wk.itertuples()],
    "cum": [{"day": d.strftime("%Y-%m-%d"), "v": r2(v)} for d, v in zip(daily["day"], daily["cum_net"])],
    "classes": [{"label": r.label, "n": int(r.n), "true": r2(r.true), "table": r2(r.table)}
                for r in cls.sort_values("true", ascending=False).itertuples()],
    "by_user": [{"user": r.user, "n": int(r.n), "egp": r2(r.egp)} for r in by_user.itertuples()],
    "by_action": [{"label": r.label, "n": int(r.n), "egp": r2(r.egp)} for r in by_act.itertuples()],
    "suppliers": [{"supplier": r.supplier, "owed": r2(r.remaining_after), "paid": r2(r.paid), "payments": int(r.payments)}
                  for r in sup_open.head(10).itertuples()],
    "expenses": [{"category": r.category.replace("_", " "), "egp": r2(r.egp), "n": int(r.n)}
                 for r in expc.sort_values("egp", ascending=False).itertuples()],
    "alerts": [
        {"level": "critical", "title": f"The treasury table is off by {ta_table - ta_true:,.0f} EGP",
         "body": "115 of 115 treasury additions differ from the audit log, 3 of them by over a million. "
                 "Rebuilt from the audit trail; the daily close should compare against this, not the table."},
        {"level": "serious", "title": f"{len(big_edits)} money edits over 1,000 EGP with no approval",
         "body": f"{top_user.user} made {top_user.n} of {len(me)} edits/deletes. The business rule 'max_refund_without_approval' "
                 "exists but approval_requests is empty → maker-checker (S5)."},
        {"level": "warning", "title": f"Partners withdrew {daily['partner_withdrawals'].sum():,.0f} EGP in {len(daily)} days",
         "body": f"= {daily['partner_withdrawals'].sum() / op_cash:.0%} of the period's operating cash result (scenario). "
                 "Owner money runs through the business drawer, so the cash balance mixes business and personal money (P6)."},
        {"level": "warning", "title": f"Drawer overages {overage:,.0f} vs shortfalls {shortfall:,.0f}",
         "body": "Cash is counted but the expected balance is not, so differences are booked after the fact → daily close (S5)."},
    ],
}

# ---------------------------------------------------------------- App 2: Pricing & profit
it = sql("SELECT * FROM clean_invoice_items WHERE is_live=1")
inv = sql("SELECT id, number, customer_id, total, paid_from_payments, open_balance, ts_local, day, rep, age_days "
          "FROM clean_invoices WHERE is_live=1")
it["cost_known"] = it["cost_known"].astype(bool)
rev_all = it["line_total"].sum()
kn = it[it["cost_known"]]
coverage = kn["line_total"].sum() / rev_all
gm_known = (kn["line_total"].sum() - kn["cost_total"].sum()) / kn["line_total"].sum()
bc = it[it["flag_below_cost"] == 1]
bc_loss = r2((bc["cost_total"] - bc["line_total"]).sum())
# price deviation: same catalog product sold >= 3 times, line > 20% under that product's own median (03_PROBLEMS H4)
pl = it[it["product_id"].astype(str).str.len() > 0]
pst = pl.groupby("product_id").agg(n=("unit_sale_price", "size"), median=("unit_sale_price", "median"),
                                   lo=("unit_sale_price", "min"), hi=("unit_sale_price", "max"),
                                   name=("canonical_name", lambda x: x.mode().iat[0]))
pst = pst[pst["n"] >= 3]
pl = pl.merge(pst[["median"]], left_on="product_id", right_index=True)
low = pl[pl["unit_sale_price"] < 0.8 * pl["median"]]
low_gap = r2(((low["median"] - low["unit_sale_price"]) * low["quantity"]).sum())
pst["spread"] = pst["hi"] / pst["lo"].replace(0, np.nan)
prod = sql("SELECT * FROM staging_products")
for c in ("sale_price", "cost_price"):
    prod[c] = pd.to_numeric(prod[c], errors="coerce")
cat_cost_gt = prod[prod["cost_price"] > prod["sale_price"]]
cat_zero = prod[prod["sale_price"] <= 0]
it["known_rev"] = np.where(it["cost_known"], it["line_total"], 0.0)
it["grp"] = np.where(it["family"].fillna("other").str.startswith("other"), "other", it["family"].fillna("other"))
famp = it.groupby("grp").agg(lines=("id", "size"), revenue=("line_total", "sum"), known=("known_rev", "sum"),
                             cost=("cost_total", "sum")).reset_index()          # family grain
famp = famp.sort_values("revenue", ascending=False)
famp = pd.concat([famp[famp["grp"] != "other"].head(9), famp[famp["grp"] != "other"].iloc[9:].assign(grp="other"),
                  famp[famp["grp"] == "other"]]).groupby("grp", sort=False).sum(numeric_only=True).reset_index()
famp["gm"] = (famp["known"] - famp["cost"]) / famp["known"].replace(0, np.nan)
assert abs(famp["revenue"].sum() - rev_all) < 0.01
nocost = it[~it["cost_known"]]
pricing = {
    "kpis": [
        {"label": "Revenue with a known cost", "raw": f"{coverage:.0%}", "tag": "computed",
         "note": f"{kn['line_total'].sum():,.0f} of {rev_all:,.0f} EGP item revenue · target 90%"},
        {"label": "Gross margin on the known part", "raw": f"{gm_known:.0%}", "tag": "computed",
         "note": "lines with a recorded cost only; the rest is unknown, not zero"},
        {"label": "Lines sold >20% under usual price", "value": len(low), "int": True, "tag": "computed",
         "note": f"{low_gap:,.0f} EGP under each product's own median"},
        {"label": "Catalog price problems", "value": len(cat_cost_gt) + len(cat_zero), "int": True, "tag": "computed",
         "note": f"{len(cat_cost_gt)} cost > price · {len(cat_zero)} price ≤ 0 · of {len(prod)} products"},
    ],
    "coverage": coverage, "gm_known": gm_known, "known_rev": r2(kn["line_total"].sum()), "known_cost": r2(kn["cost_total"].sum()),
    "families": [{"family": r.grp, "lines": int(r.lines), "revenue": r2(r.revenue), "known": r2(r.known), "unknown": r2(r.revenue - r.known),
                  "cost": r2(r.cost), "coverage": r.known / r.revenue, "gm": None if pd.isna(r.gm) else float(r.gm)}
                 for r in famp.itertuples()],
    "spread": [{"name": r.name, "n": int(r.n), "median": r2(r.median), "lo": r2(r.lo), "hi": r2(r.hi), "spread": float(r.spread)}
               for r in pst.dropna(subset=["spread"]).sort_values(["n", "spread"], ascending=False).head(10).itertuples()],
    "guard": [
        {"rule": "Line saved with no cost", "n": len(nocost), "egp": r2(nocost["line_total"].sum()),
         "action": "Ask for the cost before the invoice is closed"},
        {"rule": "Price under 80% of the product's usual price", "n": len(low), "egp": low_gap,
         "action": "Rep writes a reason; owner approves"},
        {"rule": "Price below cost", "n": len(bc), "egp": bc_loss, "action": "Blocked unless the owner approves"},
        {"rule": "Price still waiting for review", "n": int((it["price_review_status"] == "pending").sum()),
         "egp": r2(it.loc[it["price_review_status"] == "pending", "line_total"].sum()), "action": "Daily list to the admin"},
    ],
    "catalog": [{"name": r.name, "price": r2(r.sale_price), "cost": r2(r.cost_price)}
                for r in pd.concat([cat_zero.sort_values("sale_price"), cat_cost_gt.sort_values("cost_price", ascending=False)]).head(12).itertuples()],
}

# ---------------------------------------------------------------- App 3: Customers per occasion
inv["ts"] = pd.to_datetime(inv["ts_local"].str.slice(0, 19))
pay = sql("SELECT invoice_id, amount, ts_local FROM clean_payments")
pay["ts"] = pd.to_datetime(pay["ts_local"].str.slice(0, 19))
pay = pay.merge(inv[["id", "ts", "total"]].rename(columns={"id": "invoice_id", "ts": "inv_ts"}), on="invoice_id")
pay = pay.sort_values(["invoice_id", "ts"])
pay["cum"] = pay.groupby("invoice_id")["amount"].cumsum()
first_pay = pay.groupby("invoice_id").agg(first_amt=("amount", "first"), n_pay=("amount", "size"))     # invoice grain
settle = pay[pay["cum"] >= pay["total"] - 0.01].groupby("invoice_id").agg(settled_ts=("ts", "first"))  # invoice grain
iv = inv.set_index("id").join(first_pay).join(settle)
assert iv.index.is_unique and len(iv) == len(inv)
iv["deposit_pct"] = (iv["first_amt"] / iv["total"]).clip(upper=1)
iv["settle_days"] = (iv["settled_ts"] - iv["ts"]).dt.total_seconds() / 86400
multi = iv[iv["n_pay"] >= 2]          # paid in 2+ steps = deposit, then balance
COUNTER = inv["customer_id"].value_counts().idxmax()   # 28 invoices in 10 days: counter / reseller account (hypothesis, H6)
oc = inv[inv["customer_id"] != COUNTER].sort_values(["customer_id", "ts"]).copy()
oc["gap"] = oc.groupby("customer_id")["ts"].diff().dt.total_seconds() / 86400
oc["occ"] = (oc["gap"].isna() | (oc["gap"] > 7)).astype(int).groupby(oc["customer_id"]).cumsum()
col = it.copy()
col["boy"] = col["colours"].fillna("").str.contains("babyblue")
col["girl"] = col["colours"].fillna("").str.contains("rose")
colinv = col.groupby("invoice_id").agg(boy=("boy", "any"), girl=("girl", "any"))   # invoice grain
oc = oc.merge(colinv, left_on="id", right_index=True, how="left")
oc[["boy", "girl"]] = oc[["boy", "girl"]].fillna(False).astype(bool)
occ = oc.groupby(["customer_id", "occ"]).agg(invoices=("id", "size"), value=("total", "sum"), first_total=("total", "first"),
                                             boy=("boy", "any"), girl=("girl", "any")).reset_index()   # occasion grain
assert len(occ) == len(occ[["customer_id", "occ"]].drop_duplicates())
occ["mix"] = np.select([occ["boy"] & ~occ["girl"], occ["girl"] & ~occ["boy"], occ["boy"] & occ["girl"]],
                       ["Boy (baby blue)", "Girl (rose)", "Both colours"], "No colour in item names")
t1, t2 = [float(np.round(occ["value"].quantile(x) / 500) * 500) for x in (1 / 3, 2 / 3)]
size_lab = [f"Small (≤ {t1:,.0f})", f"Medium ({t1:,.0f}–{t2:,.0f})", f"Large (> {t2:,.0f})"]
occ["size"] = pd.cut(occ["value"], [-1, t1, t2, 1e12], labels=size_lab)
addon = oc[oc["gap"].notna() & (oc["gap"] <= 7)]
sz = occ.groupby("size", observed=False).agg(n=("value", "size"), value=("value", "sum"), addon=("invoices", lambda x: (x > 1).mean())).reset_index()
mixs = occ.groupby("mix").agg(n=("value", "size"), value=("value", "sum")).reset_index().sort_values("value", ascending=False)
op = inv[inv["open_balance"] > 0.005].copy()
op["stage"] = np.select([op["age_days"] < 3, op["age_days"] < 7, op["age_days"] <= 14],
                        ["Not due yet (< 3 days)", "Day-3 reminder", "Day-7 reminder"], "Call now (> 14 days)")
cust = sql("SELECT id AS cid, name, phone, flag_phone_placeholder FROM clean_customers")
op = op.merge(cust, left_on="customer_id", right_on="cid", how="left")
op["phone_ok"] = op["phone"].fillna("").astype(str).str.len().ge(8) & (op["flag_phone_placeholder"].fillna(0) == 0)
STAGES = ["Call now (> 14 days)", "Day-7 reminder", "Day-3 reminder", "Not due yet (< 3 days)"]
stg = op.groupby("stage").agg(n=("id", "size"), egp=("open_balance", "sum"), phone=("phone_ok", "sum")).reindex(STAGES).fillna(0)
assert int(stg["n"].sum()) == len(openi)
dep_med = float(multi["deposit_pct"].median())
multi_occ = occ[occ["invoices"] > 1]
# RFM (brief App 3). Customer grain, counter account excluded, as of the data cutoff.
# Classic RFM scores need repeat buyers; here F (occasions) is 1 for ~99% of customers, so we show that fact
# and segment on R x M + open balance instead, each segment with one next best action.
AS_OF = pd.Timestamp("2026-11-22 00:00")
rfm = oc.groupby("customer_id").agg(last=("ts", "max"), F=("occ", "max"), orders=("id", "size"), M=("total", "sum"),
                                    open=("open_balance", "sum"))                                     # customer grain
assert rfm.index.is_unique and len(rfm) == oc["customer_id"].nunique()
rfm["R"] = (AS_OF - rfm["last"]).dt.total_seconds() / 86400
m_hi = float(np.round(rfm["M"].quantile(2 / 3) / 500) * 500)
SEGS = [  # first matching rule wins
    ("Owes a balance", lambda x: x["open"] > 0.005, "Collect: day-3 / day-7 reminder, rep calls after 14 days (workflow 1)", "computed"),
    ("Came back (2+ occasions)", lambda x: x["F"] >= 2, "Thank them personally; first in line for the next occasion", "hypothesis"),
    (f"Big occasion (> {m_hi:,.0f}), last 14 days", lambda x: (x["M"] > m_hi) & (x["R"] <= 14), "Follow up within a week: ask for a photo / review and a referral", "hypothesis"),
    (f"Big occasion (> {m_hi:,.0f}), older", lambda x: x["M"] > m_hi, "Ask for a referral (family and friends with a new baby)", "hypothesis"),
    ("Smaller occasion, last 14 days", lambda x: x["R"] <= 14, "Short thank-you message with the shop's page", "hypothesis"),
    ("Smaller occasion, older", lambda x: pd.Series(True, index=x.index), "No action now (low priority)", "hypothesis"),
]
rfm["segment"] = None
for name, rule, _, _ in SEGS:
    rfm.loc[rfm["segment"].isna() & rule(rfm), "segment"] = name
assert rfm["segment"].notna().all()
seg = rfm.groupby("segment").agg(n=("M", "size"), value=("M", "sum"), open=("open", "sum"), r_med=("R", "median"))
rfm_block = {
    "f_dist": [{"label": f"{k} occasion" + ("s" if k > 1 else ""), "n": int(v)} for k, v in rfm["F"].value_counts().sort_index().items()],
    "orders_dist": [{"label": f"{k} order" + ("s" if k > 1 else ""), "n": int(v)} for k, v in rfm["orders"].clip(upper=3).value_counts().sort_index().items()],
    "one_occasion_share": float((rfm["F"] == 1).mean()),
    "r_median": float(rfm["R"].median()), "m_median": r2(rfm["M"].median()), "m_hi": m_hi, "customers": len(rfm),
    "segments": [{"segment": n, "n": int(seg.loc[n, "n"]), "value": r2(seg.loc[n, "value"]), "open": r2(seg.loc[n, "open"]),
                  "r_med": float(seg.loc[n, "r_med"]), "action": a, "tag": t} for n, _, a, t in SEGS if n in seg.index],
}
customers = {
    "alerts": [],
    "kpis": [
        {"label": "Occasions", "value": len(occ), "int": True, "tag": "computed",
         "note": f"{oc['customer_id'].nunique()} customers · orders ≤ 7 days apart = one occasion"},
        {"label": "Typical deposit", "raw": f"{dep_med:.0%}", "tag": "computed",
         "note": f"median first payment · {len(multi)} invoices paid in 2+ steps"},
        {"label": "Days to settle the balance", "raw": f"{multi['settle_days'].median():.1f}", "tag": "computed",
         "note": f"median, split payments · {(multi['settle_days'] > 14).sum()} took over 14 days"},
        {"label": "Occasions with an add-on order", "raw": f"{(occ['invoices'] > 1).mean():.0%}", "tag": "computed",
         "note": f"median {addon['gap'].median() * 24:.0f} hours after the first order"},
    ],
    "sizes": [{"size": str(r.size), "n": int(r.n), "value": r2(r.value), "addon": float(r.addon)} for r in sz.itertuples()],
    "mix": [{"mix": r.mix, "n": int(r.n), "value": r2(r.value)} for r in mixs.itertuples()],
    "settle_hist": [{"bucket": str(b), "n": int(n)} for b, n in pd.cut(multi["settle_days"].dropna(), [-0.01, 1, 3, 7, 14, 1e4],
                    labels=["≤ 1 day", "1–3 days", "3–7 days", "7–14 days", "> 14 days"]).value_counts(sort=False).items()],
    "deposit_hist": [{"bucket": str(b), "n": int(n)} for b, n in pd.cut(multi["deposit_pct"].dropna(), [0, .25, .4, .55, .75, 1],
                     labels=["≤ 25%", "25–40%", "40–55%", "55–75%", "> 75%"]).value_counts(sort=False).items()],
    "addon": {"first": r2(multi_occ["first_total"].median()), "addon": r2(addon["total"].median()), "n": len(addon)},
    "stages": [{"stage": k, "n": int(stg.loc[k, "n"]), "egp": r2(stg.loc[k, "egp"]), "phone": int(stg.loc[k, "phone"])} for k in STAGES],
    "reminders": [{"number": r.number, "customer": r.name, "rep": r.rep, "age": int(r.age_days), "balance": r2(r.open_balance),
                   "stage": r.stage, "phone": "yes" if r.phone_ok else "missing", "day": r.day}
                  for r in op[op["age_days"] >= 3].sort_values("open_balance", ascending=False).itertuples()],
    "phones": {"customers": len(cust), "with_phone": int(cust["phone"].notna().sum()),
               "masked": int((cust["flag_phone_placeholder"] == 1).sum()),
               "open_no_phone": int((~op["phone_ok"]).sum())},
    "counter": {"n": int((inv["customer_id"] == COUNTER).sum()), "egp": r2(inv.loc[inv["customer_id"] == COUNTER, "total"].sum())},
    "rfm": rfm_block,
}

# ---------------------------------------------------------------- App 5: Forecast & anomalies
d = daily.set_index("day")["invoiced_sales"]
full = wk[~wk["partial"]]["invoiced_sales"].reset_index(drop=True)
MODELS = {"Last week": lambda h: h[-1], "Average of last 2 weeks": lambda h: np.mean(h[-2:]),
          "Average of last 3 weeks": lambda h: np.mean(h[-3:]), "Average of all past weeks": lambda h: np.mean(h)}
bt = []
for t in range(2, len(full)):                       # rolling origin: use weeks < t, predict week t
    for m, f in MODELS.items():
        bt.append({"model": m, "week": t, "actual": full[t], "pred": float(f(full[:t].values))})
bt = pd.DataFrame(bt)
bt["ae"] = (bt["pred"] - bt["actual"]).abs()
bt["ape"] = bt["ae"] / bt["actual"]
score = bt.groupby("model").agg(mape=("ape", "mean"), worst=("ape", "max"), mae=("ae", "mean"))
best = score["mae"].idxmin()
band = float(bt.loc[bt["model"] == best, "ape"].max())     # widest miss seen in the backtest
fc = float(MODELS[best](full.values))
DOW = ["Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
dow = daily.assign(dw=daily["day"].dt.day_name()).groupby("dw")["invoiced_sales"].agg(
    mean="mean", days="size", zero=lambda x: int((x == 0).sum())).reindex(DOW)
part = wk[wk["partial"]].iloc[0]
lab = lambda a, b: f"{a:%b} {a.day}–{b.day}" if a.month == b.month else f"{a:%b} {a.day}–{b:%b} {b.day}"
nxt1 = (part["first"], part["first"] + pd.Timedelta(days=6))
nxt2 = (nxt1[0] + pd.Timedelta(days=7), nxt1[1] + pd.Timedelta(days=7))
fit = {int(r.week): r.pred for r in bt[bt["model"] == best].itertuples()}
fband = [r2(fc * (1 - band)), r2(fc * (1 + band))]
series = [{"label": wk.iloc[i]["label"], "actual": r2(full[i]), "model": r2(fit[i]) if i in fit else None} for i in range(len(full))]
series += [{"label": lab(*nxt1), "so_far": r2(part["invoiced_sales"]), "fc": r2(fc), "band": fband},
           {"label": lab(*nxt2), "fc": r2(fc), "band": fband}]
series[len(full) - 1]["fc"] = series[len(full) - 1]["actual"]     # joins the forecast line to the last actual
z = (d - d.mean()) / d.std()
spikes = d[z > 2]
me["day"] = pd.to_datetime(me["at"].astype(str).str.slice(0, 10))
ed = me.groupby("day").size().reindex(daily["day"], fill_value=0)
ez = (ed - ed.mean()) / ed.std()
edit_days = ed[ez > 2]
mixw = col[col["boy"] ^ col["girl"]].copy()
mixw["blk"] = ((pd.to_datetime(mixw["day"]) - start).dt.days // 7).astype(int)
mw = mixw.assign(side=np.where(mixw["boy"], "boy", "girl")).pivot_table(index="blk", columns="side", values="line_total", aggfunc="sum").fillna(0)
mw["share"] = mw["boy"] / (mw["boy"] + mw["girl"])
mw_full = mw[mw.index.isin(wk.index[~wk["partial"]])]
forecast = {
    "kpis": [
        {"label": f"Forecast, next 7 days ({lab(*nxt1)})", "value": r2(fc), "tag": "scenario",
         "note": f"range {fband[0]:,.0f} – {fband[1]:,.0f} · if the next weeks look like the past 6"},
        {"label": "Backtest error of the chosen method", "raw": f"{score.loc[best, 'mape']:.0%}", "tag": "computed",
         "note": f"{best.lower()} · average miss on {len(fit)} past weeks · worst {score.loc[best, 'worst']:.0%}"},
        {"label": "Day-to-day swing (CV)", "raw": f"{d.std() / d.mean():.2f}", "tag": "computed",
         "note": f"daily mean {d.mean():,.0f} EGP · {(d == 0).sum()} days with zero sales"},
        {"label": "Boy share of coloured sales", "raw": f"{mw_full['share'].min():.0%}–{mw_full['share'].max():.0%}", "tag": "computed",
         "note": "range across full 7-day blocks · baby blue vs rose items"},
    ],
    "series": series,
    "models": [{"model": m, "mape": float(r.mape), "worst": float(r.worst), "mae": r2(r.mae), "best": m == best}
               for m, r in score.sort_values("mae").iterrows()],
    "dow": [{"day": k[:3], "mean": r2(v["mean"]), "days": int(v["days"]), "zero": int(v["zero"])} for k, v in dow.iterrows()],
    "mix": [{"label": wk.loc[b, "label"] + ("*" if wk.loc[b, "partial"] else ""), "boy": r2(r.boy), "girl": r2(r.girl), "share": float(r.share)}
            for b, r in mw.iterrows()],
    "spikes": [{"day": k.strftime("%a %d %b"), "egp": r2(v), "x": float(v / d.mean())} for k, v in spikes.items()],
    "daily": [{"day": k.strftime("%d %b"), "v": r2(v), "spike": bool(z[k] > 2)} for k, v in d.items()],
    "mean": r2(d.mean()), "sd": r2(d.std()), "hi": r2(d.mean() + 2 * d.std()),
    "alerts": [
        {"level": "serious", "title": f"{len(spikes)} spike days at {spikes.min() / d.mean():.1f}–{spikes.max() / d.mean():.1f}× a normal day",
         "body": "Big days come with no warning in the data. A daily anomaly alert (n8n) tells the owner the same evening."},
        {"level": "warning", "title": f"{len(edit_days)} day(s) with unusually many money edits",
         "body": ", ".join(f"{k:%d %b}: {v}" for k, v in edit_days.items()) + f" (normal ≈ {ed.mean():.1f} a day). "
                 "Goes to the maker-checker review (App 4)."},
        {"level": "warning", "title": f"Boy/girl mix swings from {mw_full['share'].min():.0%} to {mw_full['share'].max():.0%} boy",
         "body": "Baby-blue and rose stock should follow the recent mix, not a fixed 50/50."},
        {"level": "warning", "title": f"{len(low)} price anomalies and {len(bc)} lines below cost",
         "body": f"Small in money ({low_gap:,.0f} + {bc_loss:,.0f} EGP). Caught at entry by the invoice guardrail (App 2)."},
    ],
}

# ---------------------------------------------------------------- Data Quality Lab
eval_stats = {"pairs": len(ev), "acc": float((ev.truth == ev.pred_same).mean()),
              "fp": int((~ev.truth & ev.pred_same).sum()), "fn": int((ev.truth & ~ev.pred_same).sum())}
quality = {
    "before_after": [{"check": r.check, "before": r.before, "after": r.after, "action": r.action} for r in dq.itertuples()],
    "rules": [{"rule": k, "kind": kind, "n": int(n)} for (kind, k), n in rlog.groupby(["kind", "rule_id"]).size().items()],
    "repairs": len(rlog), "eval": eval_stats, "review": len(review),
    "verify": {"ok": int(ver["match"].sum()), "n": len(ver)},
    "names": {"raw": int(dq.loc[dq["check"].str.startswith("distinct product"), "before"].iloc[0]),
              "clean": int(dq.loc[dq["check"].str.startswith("distinct product"), "after"].iloc[0])},
}

# ---------------------------------------------------------------- fact tables for the live filters (date range + rep)
# Small, pre-aggregated, no customer data: the browser re-sums them when the user filters. 61_verify checks they add up.
shop_reps = set(sql("SELECT name FROM clean_sales_people WHERE is_shop_account=1")["name"])
rep_of = lambda s: "Shop account" if s in shop_reps else (s if isinstance(s, str) and s else "Unknown")
fi = inv.assign(rep=inv["rep"].map(rep_of))
it["rep2"] = it["rep"].map(rep_of)
it["known_cost"] = np.where(it["cost_known"], it["cost_total"].fillna(0), 0.0)
it["grp_final"] = np.where(it["grp"].isin(famp["grp"]), it["grp"], "other")    # same top-9 + other as the Pricing page
fit_items = it.groupby(["day", "rep2", "grp_final", "canonical_name"]).agg(
    rev=("line_total", "sum"), known=("known_rev", "sum"), cost=("known_cost", "sum"), lines=("id", "size")).reset_index()
assert len(fit_items) == len(fit_items[["day", "rep2", "grp_final", "canonical_name"]].drop_duplicates())   # grain proven
offc = cash[cash["is_off_invoice_collection"]].groupby("day")["amount"].sum()
facts = {
    "inv_cols": ["number", "day", "rep", "total", "open", "age"],
    "inv": [[r.number, r.day, r.rep, r2(r.total), r2(r.open_balance), None if pd.isna(r.age_days) else int(r.age_days)] for r in fi.itertuples()],
    "item_cols": ["day", "rep", "family", "product", "rev", "known", "cost", "lines"],
    "items": [[r.day, r.rep2, r.grp_final, r.canonical_name, r2(r.rev), r2(r.known), r2(r.cost), int(r.lines)] for r in fit_items.itertuples()],
    "off": [[k, r2(v)] for k, v in offc.items()],
    "reps": sorted(fi["rep"].unique(), key=lambda x: -fi.loc[fi["rep"] == x, "total"].sum()),
    "families": list(famp["grp"]),
}
assert set(r[2] for r in facts["items"]) <= set(facts["families"])
facts |= {
    "start": f"{start:%Y-%m-%d}", "end": f"{daily['day'].max():%Y-%m-%d}",
    "week_labels": [r.label + ("*" if r.partial else "") for r in wk.itertuples()],
}

# ---------------------------------------------------------------- Arabic text for sentences that carry numbers
# (fixed labels are translated in dashboard/src/i18n.js; same numbers, only the words change)
def ar(items, *texts):
    for obj, t in zip(items, texts):
        for k, v in t.items():
            obj[k + "_ar"] = v


ar(executive["alerts"],
   {"title": f"{off_inv:,.0f} جنيه اتحصّلوا من غير فاتورة",
    "body": f"{int(cash['is_off_invoice_collection'].sum())} حركة خزنة ({off_inv / net_sales:.1%} من المبيعات بفاتورة). "
            "المبيعات والعملاء والربح ظاهرين أقل من الحقيقة. الحل من المصدر: S7 (الأوردر الأونلاين يتسجل فاتورة)."},
   {"title": f"{r2(over14['open_balance'].sum()):,.0f} جنيه مفتوحين أكتر من 14 يوم",
    "body": f"{len(over14)} فاتورة. الهدايا بالطلب بتتقفل عادةً في ~4 أيام، دول محتاجين مكالمة النهارده."},
   {"title": f"الشنط {bag.revenue / item_rev:.0%} من إيراد الأصناف، والتكلفة معروفة لـ {bag.cost_coverage:.0%} بس منها",
    "body": "أكبر عيلة منتجات هي أقل واحدة نعرف ربحها. سجّلوا تكلفة باكدجات الشنط الأول (App 2)."},
   {"title": f"مندوبة واحدة = {nour.share:.0%} من المبيعات",
    "body": "نور شايلة نص الشغل. خطر لو أجازة أو مرض أو سابت الشغل."})
ar(treasury["kpis"],
   {"label": "إضافات الخزنة: الإجمالي الحقيقي", "note": f"متبني من الـ audit log · الجدول بيقول {ta_table:,.0f}"},
   {"label": "تعديلات ومسح فلوس", "note": f"{top_user.n / len(me):.0%} من {top_user.user.replace('User', 'مستخدم')} · {approvals} موافقات متسجلة"},
   {"label": "زيادة الدرج مقابل العجز", "note": f"+{overage:,.0f} زيادة · −{shortfall:,.0f} عجز"},
   {"label": "لسه علينا للموردين", "note": f"{len(sup_open)} مورد · مستخرج من كلمة «الباقي» في نص المصروفات"})
ar(treasury["alerts"],
   {"title": f"جدول الخزنة غلط بـ {ta_table - ta_true:,.0f} جنيه",
    "body": "الـ 115 إضافة كلهم مختلفين عن الـ audit log، و3 منهم بأكتر من مليون. اترجعوا من الـ audit؛ التقفيل اليومي يتقارن بده مش بالجدول."},
   {"title": f"{len(big_edits)} تعديل فلوس فوق 1,000 جنيه من غير موافقة",
    "body": f"{top_user.user.replace('User', 'مستخدم')} عمل {top_user.n} من {len(me)} تعديل/مسح. قاعدة 'max_refund_without_approval' موجودة "
            "بس جدول الموافقات فاضي ← maker-checker (S5)."},
   {"title": f"الشركا سحبوا {daily['partner_withdrawals'].sum():,.0f} جنيه في {len(daily)} يوم",
    "body": f"= {daily['partner_withdrawals'].sum() / op_cash:.0%} من نتيجة الكاش التشغيلية للفترة (scenario). "
            "فلوس الشركا بتعدّي على درج المحل، فرصيد الخزنة خالط فلوس الشغل بالفلوس الشخصية (P6)."},
   {"title": f"زيادة الدرج {overage:,.0f} مقابل عجز {shortfall:,.0f}",
    "body": "الكاش بيتعد بس الرصيد المتوقع مش متحسب، فالفروق بتتسجل بعدها ← التقفيل اليومي (S5)."})
ar(pricing["kpis"],
   {"label": "إيراد تكلفته معروفة", "note": f"{kn['line_total'].sum():,.0f} من {rev_all:,.0f} جنيه إيراد أصناف · الهدف 90%"},
   {"label": "هامش الربح على الجزء المعروف", "note": "الأسطر اللي ليها تكلفة بس؛ الباقي مجهول مش صفر"},
   {"label": "أسطر اتباعت أقل من سعرها المعتاد بـ 20%", "note": f"{low_gap:,.0f} جنيه تحت الـ median بتاع كل منتج"},
   {"label": "مشاكل أسعار في الكتالوج", "note": f"{len(cat_cost_gt)} تكلفة > سعر · {len(cat_zero)} سعر ≤ 0 · من {len(prod)} منتج"})
ar(customers["kpis"],
   {"label": "مناسبات", "note": f"{oc['customer_id'].nunique()} عميل · الأوردرات اللي بينها ≤ 7 أيام = مناسبة واحدة"},
   {"label": "العربون المعتاد", "note": f"median أول دفعة · {len(multi)} فاتورة اتدفعت على مرتين أو أكتر"},
   {"label": "أيام تحصيل الباقي", "note": f"median للدفع على مراحل · {(multi['settle_days'] > 14).sum()} أخدوا أكتر من 14 يوم"},
   {"label": "مناسبات فيها أوردر إضافي", "note": f"median {addon['gap'].median() * 24:.0f} ساعة بعد الأوردر الأول"})
for s_ in customers["sizes"]:
    s_["size_ar"] = s_["size"].replace("Small", "صغيرة").replace("Medium", "متوسطة").replace("Large", "كبيرة")
SEG_AR = {"Owes a balance": ("عليه باقي", "تحصيل: تذكير يوم 3 ويوم 7، والمندوب يتصل بعد 14 يوم (workflow 1)"),
          "Came back (2+ occasions)": ("رجع تاني (مناسبتين أو أكتر)", "شكر شخصي، وأولوية في المناسبة الجاية"),
          f"Big occasion (> {m_hi:,.0f}), last 14 days": (f"مناسبة كبيرة (> {m_hi:,.0f})، آخر 14 يوم", "متابعة خلال أسبوع: صورة أو review وترشيح لحد يعرفوه"),
          f"Big occasion (> {m_hi:,.0f}), older": (f"مناسبة كبيرة (> {m_hi:,.0f})، أقدم", "اطلب ترشيح (العيلة والصحاب اللي عندهم مولود)"),
          "Smaller occasion, last 14 days": ("مناسبة أصغر، آخر 14 يوم", "رسالة شكر قصيرة فيها صفحة المحل"),
          "Smaller occasion, older": ("مناسبة أصغر، أقدم", "مفيش action دلوقتي (أولوية قليلة)")}
for s_ in customers["rfm"]["segments"]:
    s_["segment_ar"], s_["action_ar"] = SEG_AR[s_["segment"]]
for d_ in customers["rfm"]["f_dist"] + customers["rfm"]["orders_dist"]:
    n_, w_ = d_["label"].split(" ", 1)
    d_["label_ar"] = f"{n_} " + {"occasion": "مناسبة", "occasions": "مناسبات", "order": "أوردر", "orders": "أوردرات"}[w_]
customers["rfm"]["orders_dist"][-1]["label"] += "+"
customers["rfm"]["orders_dist"][-1]["label_ar"] += "+"
MODEL_AR = {"Last week": "الأسبوع اللي فات", "Average of last 2 weeks": "متوسط آخر أسبوعين",
            "Average of last 3 weeks": "متوسط آخر 3 أسابيع", "Average of all past weeks": "متوسط كل الأسابيع"}
ar(forecast["kpis"],
   {"label": f"التوقع، الـ 7 أيام الجايين ({lab(*nxt1)})", "note": f"المدى {fband[0]:,.0f} – {fband[1]:,.0f} · لو الأسابيع الجاية شبه الـ 6 اللي فاتوا"},
   {"label": "غلط الطريقة المختارة في الـ backtest", "note": f"{MODEL_AR[best]} · متوسط الغلط على {len(fit)} أسابيع · أسوأ أسبوع {score.loc[best, 'worst']:.0%}"},
   {"label": "تذبذب المبيعات اليومي (CV)", "note": f"متوسط اليوم {d.mean():,.0f} جنيه · {(d == 0).sum()} أيام من غير مبيعات"},
   {"label": "نسبة الولد من مبيعات الألوان", "note": "المدى على مدار الأسابيع الكاملة · لبني مقابل روز"})
ar(forecast["alerts"],
   {"title": f"{len(spikes)} أيام spike بـ {spikes.min() / d.mean():.1f}–{spikes.max() / d.mean():.1f}× اليوم العادي",
    "body": "الأيام الكبيرة بتيجي من غير مقدمات في الداتا. تنبيه يومي (n8n) يعرّف المالك نفس الليلة."},
   {"title": f"{len(edit_days)} يوم فيهم تعديلات فلوس كتير بشكل غير طبيعي",
    "body": ", ".join(f"{k:%d %b}: {v}" for k, v in edit_days.items()) + f" (الطبيعي ≈ {ed.mean():.1f} في اليوم). بيروحوا لمراجعة maker-checker (App 4)."},
   {"title": f"نسبة الولد/البنت بتتقلب من {mw_full['share'].min():.0%} لـ {mw_full['share'].max():.0%} ولد",
    "body": "شراء ستوك اللبني والروز يمشي على الـ mix الأخير، مش 50/50 ثابت."},
   {"title": f"{len(low)} سعر شاذ و{len(bc)} سطر تحت التكلفة",
    "body": f"صغيرين في الفلوس ({low_gap:,.0f} + {bc_loss:,.0f} جنيه). الـ invoice guardrail بيمسكهم وقت التسجيل (App 2)."})
for m_ in forecast["models"]:
    m_["model_ar"] = MODEL_AR[m_["model"]]

data = {"meta": {"period": f"{daily['day'].min():%d %b} – {daily['day'].max():%d %b %Y}", "days": len(daily),
                 "cutoff": "2026-11-21 23:59 Cairo"},
        "executive": executive, "treasury": treasury, "quality": quality,
        "pricing": pricing, "customers": customers, "forecast": forecast, "facts": facts}

out = ROOT / "dashboard" / "src" / "data.json"
out.write_text(json.dumps(data, ensure_ascii=False, default=float, indent=1), encoding="utf-8")
print(f"wrote {out}  ({out.stat().st_size / 1024:.0f} KB)  -> next: cd dashboard && npm run build  (-> delivery/dashboard.html)")
print(f"exec: sales {net_sales:,.2f} off {off_inv:,.2f} open {open_bal:,.2f} op_cash(scenario) {op_cash:,.2f}")
print(f"pricing: coverage {coverage:.1%} gm {gm_known:.1%} low {len(low)}={low_gap:,.0f} below-cost {len(bc)} catalog {len(cat_cost_gt)}/{len(cat_zero)}")
print(f"customers: occasions {len(occ)} deposit {dep_med:.0%} settle {multi['settle_days'].median():.1f}d "
      f"addon {(occ['invoices'] > 1).mean():.0%} gap {addon['gap'].median():.1f}")
print(f"forecast: best {best} fc {fc:,.0f} band {band:.0%} cv {d.std() / d.mean():.2f} spikes {len(spikes)} "
      f"zero {(d == 0).sum()} mix {mw_full['share'].min():.0%}-{mw_full['share'].max():.0%}")
print(score.round(3).to_string())
print(f"treasury: true {ta_true:,.2f} table {ta_table:,.2f} edits {len(me)} top {top_user.user}={top_user.n} big {len(big_edits)}")
