"""Phase 2, step 2: check our understanding of the data with explicit rules (Profile -> Diagnose only, no repair).

Every check = one business rule we THINK holds. If it fails, either the data is dirty or our understanding is wrong.
Output: outputs/11_quality_checks.csv (check_id, area, rule, n_total, n_fail, pct_fail, examples)
Run:    python scripts/11_profile_checks.py   (after 10_parse_dump.py)
"""
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "data" / "extracted"
OUT = ROOT / "outputs"
TOL = 0.01  # money tolerance (EGP)


def load(t):
    df = pd.read_csv(EX / f"{t}.csv", dtype=str, keep_default_na=False)
    return df.replace("", pd.NA)


def num(s):
    return pd.to_numeric(s, errors="coerce")


def ts(s):
    return pd.to_datetime(s, utc=True, errors="coerce", format="mixed")


def norm_ar(s):
    """Arabic normalisation used only to DETECT variants (never written back)."""
    if pd.isna(s):
        return s
    s = re.sub(r"[ً-ْـ]", "", str(s))      # tashkeel + tatweel
    s = re.sub("[أإآ]", "ا", s).replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"\s+", " ", s).strip().lower()


rows = []


def check(cid, area, rule, total, fail_mask_or_n, examples=None):
    n_fail = int(fail_mask_or_n.sum()) if hasattr(fail_mask_or_n, "sum") else int(fail_mask_or_n)
    rows.append({"check_id": cid, "area": area, "rule": rule, "n_total": int(total), "n_fail": n_fail,
                 "pct_fail": round(100 * n_fail / total, 1) if total else 0.0,
                 "examples": "" if examples is None else str(examples)[:300]})


inv, it, pay = load("invoices"), load("invoice_items"), load("payments")
prod, cust, addr = load("products"), load("customers"), load("customer_addresses")
exp, ta, pt = load("expenses"), load("treasury_additions"), load("partner_transactions")
sp, mps, al, ver = load("sales_people"), load("manual_product_suggestions"), load("audit_logs"), load("invoice_versions")

for c in ["subtotal", "discount_amount", "discount_value", "shipping_price", "total", "paid_amount", "remaining_amount"]:
    inv[c] = num(inv[c])
for c in ["quantity", "unit_sale_price", "unit_cost_price", "line_total"]:
    it[c] = num(it[c])
pay["amount"] = num(pay["amount"])
prod["sale_price"], prod["cost_price"] = num(prod["sale_price"]), num(prod["cost_price"])
N = len(inv)
live = inv["status"] != "CANCELLED"

# ---------------- A. Grain / keys ----------------
for name, df, key in [("invoices", inv, "id"), ("invoice_items", it, "id"), ("payments", pay, "id"),
                      ("products", prod, "id"), ("customers", cust, "id")]:
    check(f"A-{name}-pk", "grain", f"{name}.{key} is unique", len(df), df[key].duplicated())
check("A-inv-number", "grain", "invoices.number is unique", N, inv["number"].duplicated(keep=False),
      inv.loc[inv["number"].duplicated(keep=False), "number"].head(5).tolist())
check("A-receipt", "grain", "payments.receipt_number is unique", len(pay), pay["receipt_number"].duplicated(keep=False),
      pay.loc[pay["receipt_number"].duplicated(keep=False), "receipt_number"].head(5).tolist())

# ---------------- B. Orphans (cross-table) ----------------
def orphan(cid, child, col, parent, pcol="id", label=""):
    m = child[col].notna() & ~child[col].isin(parent[pcol])
    check(cid, "cross-table", label or f"{col} exists in parent", child[col].notna().sum(), m,
          child.loc[m, col].head(5).tolist())

orphan("B-item-inv", it, "invoice_id", inv, label="invoice_items.invoice_id exists in invoices")
orphan("B-item-prod", it, "product_id", prod, label="invoice_items.product_id exists in products")
orphan("B-pay-inv", pay, "invoice_id", inv, label="payments.invoice_id exists in invoices")
orphan("B-inv-cust", inv, "customer_id", cust, label="invoices.customer_id exists in customers")
orphan("B-inv-sp", inv, "sales_person_id", sp, label="invoices.sales_person_id exists in sales_people")
check("B-inv-noitems", "cross-table", "every invoice has >= 1 item", N, ~inv["id"].isin(it["invoice_id"]),
      inv.loc[~inv["id"].isin(it["invoice_id"]), "number"].head(5).tolist())
check("B-inv-nocust", "completeness", "invoice has a customer_id", N, inv["customer_id"].isna())

# ---------------- C. Invoice arithmetic ----------------
it["calc_line"] = (it["quantity"] * it["unit_sale_price"]).round(2)
m = (it["calc_line"] - it["line_total"]).abs() > TOL
check("C-line", "arithmetic", "line_total = quantity x unit_sale_price", len(it), m,
      it.loc[m, ["invoice_id", "quantity", "unit_sale_price", "line_total"]].head(3).values.tolist())

items_sum = it.groupby("invoice_id")["line_total"].sum()
inv["items_sum"] = inv["id"].map(items_sum)
m = (inv["items_sum"] - inv["subtotal"]).abs() > TOL
check("C-subtotal", "arithmetic", "subtotal = sum(line_total)", N, m,
      inv.loc[m, ["number", "subtotal", "items_sum"]].head(3).values.tolist())

calc_total = inv["subtotal"] - inv["discount_amount"].fillna(0) + inv["shipping_price"].fillna(0)
m = (calc_total - inv["total"]).abs() > TOL
check("C-total", "arithmetic", "total = subtotal - discount + shipping", N, m,
      inv.loc[m, ["number", "subtotal", "discount_amount", "total"]].head(3).values.tolist())

pay_sum = pay.groupby("invoice_id")["amount"].sum()
inv["pay_sum"] = inv["id"].map(pay_sum).fillna(0)
m = (inv["pay_sum"] - inv["paid_amount"]).abs() > TOL
check("C-paid", "cross-table", "paid_amount = sum(payments)", N, m,
      inv.loc[m, ["number", "status", "paid_amount", "pay_sum"]].head(5).values.tolist())

m = ((inv["total"] - inv["paid_amount"]) - inv["remaining_amount"]).abs() > TOL
check("C-remaining", "arithmetic", "remaining = total - paid", N, m,
      inv.loc[m, ["number", "total", "paid_amount", "remaining_amount"]].head(3).values.tolist())

exp_status = pd.Series("PARTIAL", index=inv.index)
exp_status[inv["paid_amount"] <= TOL] = "UNPAID"
exp_status[inv["remaining_amount"].abs() <= TOL] = "PAID"
m = exp_status != inv["payment_status"]
check("C-paystatus", "consistency", "payment_status matches paid/remaining", N, m,
      inv.loc[m, ["number", "payment_status", "total", "paid_amount"]].head(5).values.tolist())
check("C-overpaid", "validity", "paid_amount <= total", N, inv["paid_amount"] > inv["total"] + TOL)
check("C-disc-gt", "validity", "discount_amount <= subtotal", N, inv["discount_amount"] > inv["subtotal"] + TOL)

# ---------------- D. Validity of values ----------------
check("D-qty", "validity", "quantity > 0", len(it), ~(it["quantity"] > 0), it.loc[~(it["quantity"] > 0), "quantity"].head(5).tolist())
check("D-price0", "validity", "unit_sale_price > 0", len(it), ~(it["unit_sale_price"] > 0))
check("D-cost-null", "completeness", "unit_cost_price present", len(it), it["unit_cost_price"].isna())
m = it["unit_cost_price"] > it["unit_sale_price"]
check("D-below-cost", "validity", "unit_sale_price >= unit_cost_price (line)", len(it), m,
      it.loc[m, ["product_name", "unit_sale_price", "unit_cost_price"]].head(3).values.tolist())
m = prod["cost_price"] > prod["sale_price"]
check("D-prod-neg-margin", "validity", "product sale_price >= cost_price", len(prod), m,
      prod.loc[m, ["name", "sale_price", "cost_price"]].head(3).values.tolist())
check("D-prod-zero", "validity", "product sale_price > 0", len(prod), ~(prod["sale_price"] > 0))
check("D-pay-amt", "validity", "payment amount > 0", len(pay), ~(pay["amount"] > 0))
for name, df in [("expenses", exp), ("treasury_additions", ta), ("partner_transactions", pt)]:
    check(f"D-{name}-amt", "validity", f"{name}.amount > 0", len(df), ~(num(df["amount"]) > 0))

# ---------------- E. Dates ----------------
inv_ts, pay_ts = ts(inv["created_at"]), ts(pay["paid_at"])
start, end = inv_ts.min(), inv_ts.max()
pay_inv_ts = pay["invoice_id"].map(dict(zip(inv["id"], inv_ts)))
m = pay_ts < pay_inv_ts - pd.Timedelta(minutes=1)
check("E-pay-before-inv", "consistency", "payment paid_at >= invoice created_at", len(pay), m,
      pay.loc[m, ["receipt_number", "paid_at"]].head(3).values.tolist())
m = (inv["status"] == "CANCELLED") != inv["cancelled_at"].notna()
check("E-cancel", "consistency", "status=CANCELLED <=> cancelled_at set", N, m)
m = (inv["status"] == "CANCELLED") & (inv["paid_amount"] > TOL)
check("E-cancel-paid", "consistency", "cancelled invoice has no money kept (paid_amount = 0)", (inv["status"] == "CANCELLED").sum(), m,
      inv.loc[m, ["number", "total", "paid_amount"]].head(5).values.tolist())

# ---------------- F. Duplicates / text ----------------
cust["n_name"] = cust["name"].map(norm_ar)
cust["n_phone"] = cust["phone"].str.replace(r"\D", "", regex=True).str[-10:]
m = cust["n_phone"].notna() & cust["n_phone"].duplicated(keep=False)
check("F-cust-phone", "duplicates", "customer phone unique (digits, last 10)", cust["n_phone"].notna().sum(), m,
      cust.loc[m].sort_values("n_phone")[["id", "phone"]].head(6).values.tolist())
m = cust["n_name"].notna() & cust["n_name"].duplicated(keep=False)
check("F-cust-name", "duplicates", "customer name unique after Arabic normalisation", cust["n_name"].notna().sum(), m)
check("F-cust-phone-null", "completeness", "customer has phone", len(cust), cust["phone"].isna())

prod["n_name"] = prod["name"].map(norm_ar)
m = prod["n_name"].duplicated(keep=False)
check("F-prod-name", "duplicates", "product name unique after Arabic normalisation", len(prod), m,
      prod.loc[m].sort_values("n_name")["name"].head(6).tolist())
check("F-prod-name-raw", "duplicates", "product name unique (raw text)", len(prod), prod["name"].duplicated(keep=False))
check("F-prod-sku", "duplicates", "product sku unique", prod["sku"].notna().sum(), prod["sku"].notna() & prod["sku"].duplicated(keep=False))
sp["n_name"] = sp["name"].map(norm_ar)
check("F-sp-name", "duplicates", "sales_people name unique after normalisation", len(sp), sp["n_name"].duplicated(keep=False),
      sp.loc[sp["n_name"].duplicated(keep=False), ["id", "name", "active"]].values.tolist())
ws = prod["name"].fillna("").ne(prod["name"].fillna("").str.strip())
check("F-prod-ws", "text", "product name has no leading/trailing spaces", len(prod), ws)

# ---------------- G. Catalog link (how items connect to products) ----------------
check("G-manual", "catalog-link", "invoice item chosen from catalog (manual_product = f)", len(it), it["manual_product"] == "t")
check("G-noprod", "catalog-link", "invoice item linked to a product_id", len(it), it["product_id"].isna())
pp = it.merge(prod[["id", "sale_price", "cost_price"]], left_on="product_id", right_on="id", how="inner", suffixes=("", "_p"))
m = (pp["unit_sale_price"] - pp["sale_price"]).abs() > TOL
check("G-price-vs-catalog", "catalog-link", "linked item sold at current catalog price", len(pp), m)
m = (pp["unit_cost_price"] - pp["cost_price"]).abs() > TOL
check("G-cost-vs-catalog", "catalog-link", "linked item cost = current catalog cost", len(pp), m)
z = it["unit_cost_price"] == 0
check("G-cost0", "catalog-link", "unit_cost_price = 0 only where product_id is missing (cost unknown, not free)",
      int(z.sum()), z & it["product_id"].notna(), f"cost0={int(z.sum())} no_product={int(it['product_id'].isna().sum())}")
ph = cust["phone"].fillna("").str.contains(r"TEST|XXX|TEL:|N/A|null", case=False) | (cust["phone"].fillna("").str.len() < 8)
check("F-cust-phone-fake", "completeness", "customer phone is a real-looking number", len(cust), ph)
check("F-cust-names", "completeness", "customer names are distinct people (distinct names / customers)", len(cust),
      len(cust) - cust["name"].nunique(), f"{cust['name'].nunique()} distinct names for {len(cust)} customers")
check("G-review-pending", "catalog-link", "item price_review_status not pending", len(it), it["price_review_status"] == "pending")

# ---------------- H. Lineage: ID gaps vs audit log deletions ----------------
for table, action in [("payments", "payment_deleted"), ("expenses", "expense_deleted"),
                      ("treasury_additions", "treasury_addition_deleted"),
                      ("partner_transactions", "partner_transaction_deleted"), ("invoices", None), ("customers", None)]:
    df = load(table)
    ids = num(df["id"]).astype(int)
    gaps = int(ids.max()) - len(ids)
    deleted = int((al["action"] == action).sum()) if action else 0
    check(f"H-gap-{table}", "lineage", f"{table}: missing ids ({gaps}) explained by audit '{action}' ({deleted})",
          max(gaps, 1), abs(gaps - deleted), f"max_id={ids.max()} rows={len(ids)} gaps={gaps} audit_deleted={deleted}")

# ---------------- H2. Explain each missing id ----------------
import json


def missing_ids(df):
    ids = set(num(df["id"]).astype(int))
    return sorted(set(range(1, max(ids) + 1)) - ids)


inv_created = al["action"] == "invoice_created"
check("H-inv-created", "lineage", "audit invoice_created = invoice rows + invoice_deleted", int(inv_created.sum()),
      abs(int(inv_created.sum()) - (N + int((al["action"] == "invoice_deleted").sum()))))
del_receipts = {int(json.loads(d)["receipt_number"].split("-")[-1]) for d in al.loc[al["action"] == "payment_deleted", "details"]}
mp = missing_ids(pay)
rollback_block = [i for i in mp if 409 <= i <= 418]           # same 2026-11-08 window as invoices 289-298 / customers 256-265
unexpl = [i for i in mp if i not in del_receipts and i not in rollback_block]
check("H-pay-explained", "lineage", "missing payment ids = audit deletes + rollback block (409-418) + cascade of deleted invoice 110",
      len(mp), len(unexpl), f"deleted={sorted(del_receipts)} rollback={rollback_block} other={unexpl}")

# ---------------- T. Treasury additions: what is this money? ----------------
ta["amount"] = num(ta["amount"])


def ta_class(row):
    s, a = f"{row['reason'] or ''} {row['notes'] or ''}", row["amount"]
    if a >= 1_000_000:
        return "X1_outlier_1M"
    if a <= 0:
        return "X2_zero_or_negative"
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


ta["class"] = ta.apply(ta_class, axis=1)
ta["mentions_online"] = (ta["reason"].fillna("") + " " + ta["notes"].fillna("")).str.contains("اون ?لاين|انستا")
ta.drop(columns=["created_by_id"]).to_csv(OUT / "11_treasury_additions_classified.csv", index=False, encoding="utf-8")
check("T-outlier", "validity", "treasury addition < 1,000,000 EGP", len(ta), ta["amount"] >= 1_000_000,
      ta.loc[ta["amount"] >= 1_000_000, ["id", "amount", "reason"]].values.tolist())
coll = ta["class"] == "order_balance_collection"
check("T-unlinked", "cross-table", "money collected for an order is linked to an invoice (treasury_additions has no invoice_id)",
      len(ta), coll, f"{int(coll.sum())} rows = {ta.loc[coll, 'amount'].sum():,.2f} EGP vs open receivables "
                      f"{inv.loc[live, 'remaining_amount'].sum():,.2f} EGP")

# ---------------- write ----------------
OUT.mkdir(exist_ok=True)
res = pd.DataFrame(rows)
res.to_csv(OUT / "11_quality_checks.csv", index=False, encoding="utf-8")
print(f"window: {start} -> {end}  invoices={N} live={int(live.sum())}")
print(res[["check_id", "rule", "n_total", "n_fail", "pct_fail"]].to_string(index=False))
