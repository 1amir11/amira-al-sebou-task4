"""H10: classify free-text expenses by rules (code, not by hand) and extract the hidden supplier ledger.

Rules are ordered: the first matching category wins. Every expense keeps its rule_id so the result is auditable.
Supplier balances: reasons like "من حساب عمر شمع متبقي 3487" carry the amount STILL OWED after the payment.
We take the latest "متبقي" figure per supplier as an estimate of open payables (hypothesis-grade: text, not a ledger).

Outputs: outputs/34_expenses_classified.csv, outputs/34_supplier_balances.csv
Run: python scripts/34_expense_taxonomy.py   (from TASK 4/)
"""
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EX, OUT = ROOT / "data" / "extracted", ROOT / "outputs"

RULES = [  # (category, regex) — order matters
    ("customer_refund", r"استرجاع|مرتجع|ارجاع"),
    ("cash_shortfall", r"عجز"),
    ("owner_drawings", r"مسحوبات"),
    ("utilities_installments", r"كهرباء|قسط|تكي?يف|ايجار|إيجار|عوني|مياه|انترنت|نت "),
    ("payroll", r"قبض|مرتب|راتب|يوميه|يومية|بونص|بونس"),
    ("shipping_delivery", r"شحن|بريد|توصيل|مندوب شحن"),
    ("supplier_account_payment", r"من حساب|تصفي|خالص|تحت\s+حساب|^حساب|متبقي"),
    ("materials_purchase", r"سوداني|شيكولا|شوكل|كونكريت|تل|تول|شمع|سبح|كرات?ين|كياس|اسكوتش|سولتب|شنط|مصاحف|حمص|ملبس|"
                           r"ستان|شريط|فيونك|جبس|كريستال|اقلام|ورق|طباعه|لزق|علب|استيكر|مكرميه|خشب|توب|شفون|طار|استند|بوكس|ليزر|جلد|حلقات|صني"),
    ("hospitality", r"ضياف|اكل|غدا|فطار|شاي"),
]


def classify(text):
    for cat, rx in RULES:
        if re.search(rx, text):
            return cat, rx
    return "other", ""


def remaining(text):
    """'متبقي 70600' -> 70600 ; 'متبقي 28 الف' -> 28000 ; 'متبقي 23' (thousands shorthand) stays 23 (flagged)."""
    m = re.search(r"متبقي\s*(?:لينا\s*)?(\d+(?:[.,]\d+)?)\s*(الف|ألف)?", text)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return v * 1000 if m.group(2) else v


STOP = {"خالص", "لينا", "السبات", "قديم", "كونكريت", "مصنع", "الكبير"}  # "نثريات" = separate petty sub-account, keep


def norm_name(s):
    """Same normalisation idea as products: letters, then drop filler words, so 'محمد فواد' == 'محمد فؤاد'."""
    s = re.sub("[أإآ]", "ا", s).replace("ؤ", "و").replace("ئ", "ي").replace("ة", "ه").replace("ى", "ي")
    return " ".join(w for w in s.split() if w not in STOP).strip() or None


def supplier(text):
    m = re.search(r"(?:من\s+)?(?:تصفي[هة]\s+)?حساب\s+(.+?)(?=\s+(?:متبقي|اجمالي|من|باقي|\d)|\d|$)", text)
    return norm_name(m.group(1)) if m else None


exp = pd.read_csv(EX / "expenses.csv", dtype=str, keep_default_na=False)
exp["amount"] = pd.to_numeric(exp["amount"])
exp["text"] = (exp["reason"].str.strip() + " " + exp["notes"].str.strip()).str.strip()
exp[["category", "rule"]] = exp["text"].apply(lambda t: pd.Series(classify(t)))
exp["supplier"] = exp["text"].map(supplier)
exp["remaining_after"] = exp["text"].map(remaining)
exp.drop(columns=["text"]).to_csv(OUT / "34_expenses_classified.csv", index=False, encoding="utf-8")

tot = exp["amount"].sum()
summary = exp.groupby("category")["amount"].agg(n="size", egp="sum").sort_values("egp", ascending=False)
summary["share"] = summary["egp"] / tot
print(f"expenses {len(exp)} = {tot:,.2f} EGP | classified (not 'other'): "
      f"{(exp['category'] != 'other').mean():.1%} of rows, {exp.loc[exp['category'] != 'other', 'amount'].sum() / tot:.1%} of EGP")
print(summary.round(3).to_string())

# supplier ledger: latest remaining per supplier (by created_at)
sup = exp[exp["supplier"].notna()].sort_values("created_at")
paid = sup.groupby("supplier")["amount"].agg(payments="size", paid="sum")
last = sup[sup["remaining_after"].notna()].groupby("supplier").tail(1).set_index("supplier")[["remaining_after", "created_at"]]
ledger = paid.join(last, how="left").sort_values("paid", ascending=False)
ledger.to_csv(OUT / "34_supplier_balances.csv", encoding="utf-8")
small = ledger["remaining_after"].lt(100) & ledger["remaining_after"].gt(0)
print(f"\nsuppliers mentioned {len(ledger)} | paid to them {ledger['paid'].sum():,.0f} EGP "
      f"| suppliers with a stated remaining {ledger['remaining_after'].notna().sum()} "
      f"= {ledger['remaining_after'].sum():,.0f} EGP (of which {small.sum()} look like 'thousands' shorthand, e.g. 'متبقي 23')")
print(ledger.head(15).to_string())
