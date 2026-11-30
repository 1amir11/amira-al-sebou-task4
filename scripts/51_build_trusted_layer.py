"""S1: Trusted Data Layer  raw -> staging -> clean -> mart  (+ repair_log + before/after quality checks).

Rules: raw is READ-ONLY; 0 rows are deleted; every changed value is written to repair_log with rule, evidence and
confidence; historical invoice facts (prices, totals) are never overwritten, analysis columns are added next to them.

Inputs : data/extracted/*.csv (raw) + outputs of earlier steps:
         30_treasury_additions_true.csv (audit replay + class), 34_expenses_classified.csv, 34_supplier_balances.csv,
         30_money_edits.csv, 50_product_name_map.csv
Outputs: data/trusted/amira_trusted.sqlite   (all layers; data/ is git-ignored because it holds client rows)
         outputs/51_repair_log.csv, outputs/51_dq_before_after.csv, outputs/mart/*.csv (aggregated, for the dashboard)
Run order: 10 -> 11 -> 30 -> 34 -> 50 -> 51        Run: python scripts/51_build_trusted_layer.py (from TASK 4/)
The same logic is written in PostgreSQL dialect in sql/trusted_layer.sql.
"""
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EX, OUT = ROOT / "data" / "extracted", ROOT / "outputs"
TR, MART = ROOT / "data" / "trusted", OUT / "mart"
TR.mkdir(parents=True, exist_ok=True)
MART.mkdir(parents=True, exist_ok=True)
TZ, CUTOFF = "Africa/Cairo", pd.Timestamp("2026-11-21 23:59", tz="Africa/Cairo")
RUN_AT = datetime.now(timezone.utc).isoformat(timespec="seconds")
TOL = 0.005


def load(t):
    return pd.read_csv(EX / f"{t}.csv", dtype=str, keep_default_na=False)


def num(df, cols):
    for c in cols:
        df[c] = pd.to_numeric(df[c].replace("", np.nan))
    return df


def local(s):
    return pd.to_datetime(s, utc=True, format="mixed").dt.tz_convert(TZ)


repairs = []


def log(table, row_id, column, before, after, rule, evidence, confidence, kind="repair"):
    repairs.append({"table_name": table, "row_id": str(row_id), "column_name": column, "before_value": before,
                    "after_value": after, "rule_id": rule, "evidence": evidence, "confidence": confidence,
                    "kind": kind, "repaired_at": RUN_AT})


# ============================ STAGING: typed copies, nothing changed ============================
raw = {t: load(t) for t in ["invoices", "invoice_items", "payments", "treasury_additions", "expenses",
                            "partner_transactions", "customers", "sales_people", "audit_logs", "products"]}
stg = {t: d.copy() for t, d in raw.items()}
num(stg["invoices"], ["total", "subtotal", "paid_amount", "remaining_amount", "discount_amount", "shipping_price"])
num(stg["invoice_items"], ["quantity", "unit_sale_price", "unit_cost_price", "line_total"])
for t in ["payments", "treasury_additions", "expenses", "partner_transactions"]:
    num(stg[t], ["amount"])
for t, c in [("invoices", "created_at"), ("payments", "paid_at"), ("treasury_additions", "created_at"),
             ("expenses", "created_at"), ("partner_transactions", "created_at"), ("customers", "created_at")]:
    stg[t]["ts_local"] = local(stg[t][c])
    stg[t]["day"] = stg[t]["ts_local"].dt.strftime("%Y-%m-%d")

# ============================ CLEAN ============================
# ---- sales people: the shop name used as a "rep" (ids 5, 6) -> flag, not merged into a person
sp = stg["sales_people"].copy()
sp["name"] = sp["name"].str.strip()
sp["is_shop_account"] = sp["name"].str.contains("السبوع")
for _, r in sp[sp["is_shop_account"]].iterrows():
    log("sales_people", r["id"], "is_shop_account", "", "true", "R07_shop_account",
        "name is the shop name, not a person (02_DATA U10)", 1.0, "flag")

# ---- invoices: open balance from payments, payment_status recomputed, cancelled-with-money flag
inv = stg["invoices"].copy()
paid_by_pay = stg["payments"].groupby("invoice_id")["amount"].sum()
inv["paid_from_payments"] = inv["id"].map(paid_by_pay).fillna(0.0)
inv["is_live"] = inv["status"] != "CANCELLED"
inv["open_balance"] = np.where(inv["is_live"], (inv["total"] - inv["paid_from_payments"]).clip(lower=0), 0.0)
inv["rep"] = inv["sales_person_id"].map(dict(zip(sp["id"], sp["name"])))
inv["rep_is_shop_account"] = inv["sales_person_id"].isin(sp.loc[sp["is_shop_account"], "id"])
expected = np.where(inv["remaining_amount"] <= TOL, "PAID", np.where(inv["paid_amount"] <= TOL, "UNPAID", "PARTIAL"))
inv["payment_status_original"] = inv["payment_status"]
for i in np.where(inv["payment_status"].values != expected)[0]:
    log("invoices", inv.at[i, "id"], "payment_status", inv.at[i, "payment_status"], expected[i], "R08_payment_status",
        f"paid_amount={inv.at[i, 'paid_amount']}, remaining={inv.at[i, 'remaining_amount']}", 1.0)
inv["payment_status"] = expected
inv["flag_cancelled_money_kept"] = (~inv["is_live"]) & (inv["paid_amount"] > TOL)
for _, r in inv[inv["flag_cancelled_money_kept"]].iterrows():
    log("invoices", r["id"], "flag_cancelled_money_kept", "", r["paid_amount"], "R09_cancelled_paid",
        "status CANCELLED but paid_amount > 0 (P7 refund not recorded)", 1.0, "flag")
inv["age_days"] = np.where(inv["open_balance"] > TOL, (CUTOFF - inv["ts_local"]).dt.days, np.nan)
inv["aging_bucket"] = pd.cut(inv["age_days"], [-1, 7, 14, 30, 9999], labels=["0-7", "8-14", "15-30", "30+"]).astype(str)
inv.loc[inv["open_balance"] <= TOL, "aging_bucket"] = None

# ---- invoice items: canonical product name, cost_known, price flags (historical prices untouched)
it = stg["invoice_items"].copy()
pmap = pd.read_csv(OUT / "50_product_name_map.csv", dtype={"product_name": str}, keep_default_na=False)
pm = pmap.set_index("product_name")
it["canonical_name"] = it["product_name"].map(pm["canonical_name"])
it["family"] = it["product_name"].map(pm["family"])
it["colours"] = it["product_name"].map(pm["colours"])
it["name_method"] = it["product_name"].map(pm["method"])
it["name_confidence"] = it["product_name"].map(pm["confidence"]).astype(float)
for _, r in it[it["name_method"] != "canonical"].iterrows():
    log("invoice_items", r["id"], "canonical_name", r["product_name"], r["canonical_name"], f"R04_product_{r['name_method']}",
        "50_product_names.py: rules + local char-ngram TF-IDF cosine + attribute/token guards", r["name_confidence"])
it["cost_known"] = it["unit_cost_price"] > 0
it["unit_cost_clean"] = it["unit_cost_price"].where(it["cost_known"])     # 0 -> NULL (unknown, not free)
it["cost_total"] = it["quantity"] * it["unit_cost_clean"]
it["gross_profit"] = it["line_total"] - it["cost_total"]                  # NULL when cost unknown
for _, r in it[~it["cost_known"]].iterrows():
    log("invoice_items", r["id"], "unit_cost_clean", r["unit_cost_price"], None, "R03_cost_unknown",
        "unit_cost_price = 0 and no product_id (02_DATA U4): unknown, excluded from margin", 1.0)
it["flag_price_zero"] = it["unit_sale_price"] <= 0
it["flag_below_cost"] = it["cost_known"] & (it["unit_sale_price"] < it["unit_cost_price"])
it["flag_price_review_pending"] = it["price_review_status"] == "pending"
it = it.merge(inv[["id", "is_live", "day", "rep"]].rename(columns={"id": "invoice_id"}), on="invoice_id", how="left")

# ---- treasury additions: true amount from the audit log, original kept
ta = stg["treasury_additions"].copy()
tt = pd.read_csv(OUT / "30_treasury_additions_true.csv", dtype={"id": str})
al = stg["audit_logs"]
ev = al[al["action"].isin(["treasury_addition_created", "treasury_addition_updated"])].copy()
ev["k"] = ev["id"].astype(int)
last_ev = ev.sort_values(["created_at", "k"]).groupby("entity_id")["id"].last()
ta["amount_original"] = ta["amount"]
ta["amount"] = ta["id"].map(dict(zip(tt["id"], tt["true_amount"])))
ta["class"] = ta["id"].map(dict(zip(tt["id"], tt["class"])))
ta["flag_outlier_original"] = ta["amount_original"] >= 1_000_000
ta["is_off_invoice_collection"] = ta["class"].isin(["order_balance_collection", "small_sale_off_invoice",
                                                     "collection_off_system_invoice"])
for _, r in ta[(ta["amount"] - ta["amount_original"]).abs() > TOL].iterrows():
    rule = "R02_treasury_outlier_from_audit" if r["flag_outlier_original"] else "R01_treasury_from_audit"
    log("treasury_additions", r["id"], "amount", r["amount_original"], r["amount"], rule,
        f"audit_logs.id={last_ev.get(r['id'])} (last created/updated event)", 1.0)
for _, r in ta[ta["is_off_invoice_collection"]].iterrows():
    log("treasury_additions", r["id"], "is_off_invoice_collection", "", "true", "R10_off_invoice",
        f"class={r['class']}: money received with no invoice_id (P2)", 0.9, "flag")

# ---- payments / expenses / partner transactions: already match the audit 100% -> typed + guard columns only
pay = stg["payments"].copy()
exp = stg["expenses"].copy()
ec = pd.read_csv(OUT / "34_expenses_classified.csv", dtype={"id": str}, keep_default_na=False)
exp = exp.merge(ec[["id", "category", "rule", "supplier", "remaining_after"]], on="id", how="left")
pt = stg["partner_transactions"].copy()

# ---- customers: placeholder contact data -> NULL + flag (we never guess real numbers)
cu = stg["customers"].copy()
REAL_PHONE = re.compile(r"^\+?(?:20)?0?1[0125]\d{8}$")
for col, is_fake in [("phone", lambda v: v != "" and not REAL_PHONE.match(re.sub(r"[\s\-]", "", v))),
                     ("email", lambda v: v != "" and (v.endswith(".invalid") or "@" not in v or v.upper() == "N/A"))]:
    cu[f"{col}_original"] = cu[col]
    cu[f"flag_{col}_placeholder"] = cu[col].map(is_fake)
    for _, r in cu[cu[f"flag_{col}_placeholder"]].iterrows():
        log("customers", r["id"], col, r[col], None, f"R06_{col}_placeholder",
            "TEST/TEL:/XXX/example.invalid/N/A pattern, not a real Egyptian mobile/email", 1.0)
    cu[col] = cu[col].where(~cu[f"flag_{col}_placeholder"] & (cu[col] != ""))
cu["name_norm"] = (cu["name"].str.strip().str.replace("[أإآ]", "ا", regex=True)
                   .str.replace("ة", "ه").str.replace("ى", "ي"))

clean = {"invoices": inv, "invoice_items": it, "treasury_additions": ta, "payments": pay, "expenses": exp,
         "partner_transactions": pt, "customers": cu, "sales_people": sp}

# ============================ MART (dashboard tables) ============================
L = inv[inv["is_live"]]
LI = it[it["is_live"] == True]
days = pd.date_range("2026-10-09", "2026-11-21", freq="D").strftime("%Y-%m-%d")
daily = pd.DataFrame(index=pd.Index(days, name="day"))
daily["invoiced_sales"] = L.groupby("day")["total"].sum()
daily["invoices"] = L.groupby("day").size()
daily["collected_on_invoices"] = pay.groupby("day")["amount"].sum()
daily["collected_off_invoice"] = ta[ta["is_off_invoice_collection"]].groupby("day")["amount"].sum()
daily["cash_overage"] = ta[ta["class"] == "cash_overage"].groupby("day")["amount"].sum()
daily["owner_funding_in"] = ta[ta["class"].isin(["owner_funding_or_transfer", "opening_balance"])].groupby("day")["amount"].sum()
daily["expenses"] = exp.groupby("day")["amount"].sum()
daily["supplier_and_materials"] = exp[exp["category"].isin(["supplier_account_payment", "materials_purchase"])].groupby("day")["amount"].sum()
daily["payroll"] = exp[exp["category"] == "payroll"].groupby("day")["amount"].sum()
daily["partner_withdrawals"] = pt[pt["transaction_type"] == "withdrawal"].groupby("day")["amount"].sum()
daily["partner_deposits"] = pt[pt["transaction_type"] != "withdrawal"].groupby("day")["amount"].sum()
daily = daily.fillna(0).reset_index()
daily["cash_in"] = daily[["collected_on_invoices", "collected_off_invoice", "cash_overage", "owner_funding_in", "partner_deposits"]].sum(axis=1)
daily["cash_out"] = daily[["expenses", "partner_withdrawals"]].sum(axis=1)
daily["net_cash"] = daily["cash_in"] - daily["cash_out"]

open_inv = L[L["open_balance"] > TOL][["id", "number", "day", "rep", "customer_id", "total", "paid_from_payments",
                                         "open_balance", "age_days", "aging_bucket"]].sort_values("age_days", ascending=False)

LI = LI.assign(family_group=LI["family"].where(~LI["family"].str.startswith("other"), "other"))
fam = LI.groupby("family_group").apply(lambda d: pd.Series({
    "lines": len(d), "revenue": d["line_total"].sum(),
    "revenue_cost_known": d.loc[d["cost_known"], "line_total"].sum(),
    "gross_profit_known": d["gross_profit"].sum(min_count=1),
    "below_cost_lines": int(d["flag_below_cost"].sum())}), include_groups=False).reset_index()
fam["cost_coverage"] = fam["revenue_cost_known"] / fam["revenue"]
fam["gross_margin_known"] = fam["gross_profit_known"] / fam["revenue_cost_known"].replace(0, np.nan)
fam = fam.sort_values("revenue", ascending=False)

reps = L.groupby("rep").agg(invoices=("id", "size"), sales=("total", "sum"), open_balance=("open_balance", "sum")).reset_index()
reps["share"] = reps["sales"] / reps["sales"].sum()
reps["open_pct"] = reps["open_balance"] / reps["sales"]
reps["is_shop_account"] = reps["rep"].str.contains("السبوع")

cashbook = ta[["id", "day", "class", "method", "amount", "amount_original", "is_off_invoice_collection", "reason"]]
suppliers = pd.read_csv(OUT / "34_supplier_balances.csv")
edits = pd.read_csv(OUT / "30_money_edits.csv")
mart = {"daily": daily, "open_invoices": open_inv, "family": fam, "reps": reps, "cashbook": cashbook,
        "supplier_balances": suppliers, "money_edits": edits,
        "expenses_by_category": exp.groupby("category")["amount"].agg(n="size", egp="sum").reset_index()}

# ============================ DQ before / after ============================
fake_phone_before = stg["customers"]["phone"].map(lambda v: v != "" and not REAL_PHONE.match(re.sub(r"[\s\-]", "", v))).sum()
stg_status = np.where(stg["invoices"]["remaining_amount"] <= TOL, "PAID",
                      np.where(stg["invoices"]["paid_amount"] <= TOL, "UNPAID", "PARTIAL"))
dq = [
    ("treasury amount differs from audit log", int(len(tt[(tt["amount"] - tt["true_amount"]).abs() > TOL])),
     int(((ta["amount"] - ta["id"].map(dict(zip(tt["id"], tt["true_amount"])))).abs() > TOL).sum()), "repaired (R01/R02)"),
    ("treasury amounts >= 1,000,000 (outliers)", int((stg["treasury_additions"]["amount"] >= 1e6).sum()),
     int((ta["amount"] >= 1e6).sum()), "repaired from audit (R02), flag kept"),
    ("treasury total EGP", round(stg["treasury_additions"]["amount"].sum(), 2), round(ta["amount"].sum(), 2), "repaired"),
    ("lines where cost 0 would enter margin as free", int((stg["invoice_items"]["unit_cost_price"] == 0).sum()),
     int((it["unit_cost_clean"] == 0).sum()), "repaired: cost = NULL + cost_known flag (R03)"),
    ("distinct product names (all lines)", int(stg["invoice_items"]["product_name"].nunique()),
     int(it["canonical_name"].nunique()), "standardised (R04), low-confidence pairs sent to review"),
    ("customer placeholder phones stored as real", int(fake_phone_before), int(cu["phone"].notna().sum()),
     "set NULL + flag (R06)"),
    ("payment_status inconsistent with paid/remaining", int((stg["invoices"]["payment_status"].values != stg_status).sum()),
     int((inv["payment_status"].values != expected).sum()), "recomputed (R08)"),
    ("off-invoice collections without a flag", int(ta["is_off_invoice_collection"].sum()), 0, "flagged (R10); fix at source = S7"),
    ("cancelled invoices keeping money, unflagged", int(inv["flag_cancelled_money_kept"].sum()), 0, "flagged (R09)"),
    ("rep = shop account, unflagged", int(sp["is_shop_account"].sum()), 0, "flagged (R07)"),
]
rows_check = [(f"rows {t}: raw vs clean", len(raw[t]), len(clean[t]), "0 deleted" if len(raw[t]) == len(clean[t]) else "MISMATCH")
              for t in clean]
dq_df = pd.DataFrame(dq + rows_check, columns=["check", "before", "after", "action"])
assert all(len(raw[t]) == len(clean[t]) for t in clean), "a clean table lost or gained rows"

# ============================ WRITE ============================
rl = pd.DataFrame(repairs)
rl.insert(0, "repair_id", range(1, len(rl) + 1))


def to_sql_ready(df):
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].astype(str)
    return df


db_path = TR / "amira_trusted.sqlite"
if db_path.exists():
    db_path.unlink()                                       # derived file, rebuilt every run (raw is untouched)
db = sqlite3.connect(db_path)
for t, d in stg.items():
    to_sql_ready(d).to_sql(f"staging_{t}", db, index=False)
for t, d in clean.items():
    to_sql_ready(d).to_sql(f"clean_{t}", db, index=False)
for t, d in mart.items():
    to_sql_ready(d).to_sql(f"mart_{t}", db, index=False)
    d.to_csv(MART / f"{t}.csv", index=False, encoding="utf-8")
rl.to_sql("clean_repair_log", db, index=False)
dq_df.to_sql("mart_dq_before_after", db, index=False)
db.close()
rl.to_csv(OUT / "51_repair_log.csv", index=False, encoding="utf-8")
dq_df.to_csv(OUT / "51_dq_before_after.csv", index=False, encoding="utf-8")

print(f"repair_log: {len(rl)} entries")
print(rl.groupby(["kind", "rule_id"]).size().to_string())
print("\n" + dq_df.to_string(index=False))
print(f"\nmart: {', '.join(f'{k}({len(v)})' for k, v in mart.items())}")
print(f"KEY: net sales {L['total'].sum():,.2f} | off-invoice {ta.loc[ta['is_off_invoice_collection'], 'amount'].sum():,.2f} "
      f"| open {L['open_balance'].sum():,.2f} ({(L['open_balance'] > TOL).sum()} inv) "
      f"| treasury true {ta['amount'].sum():,.2f} | cost coverage {LI.loc[LI['cost_known'], 'line_total'].sum() / LI['line_total'].sum():.1%}")
