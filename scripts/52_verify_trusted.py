"""S1 verification: check the trusted layer through a second path (plain SQL on data/trusted/amira_trusted.sqlite)
against the Phase 4 verified values (outputs/40_verification.csv, computed from RAW by different code),
and check that the repair log fully explains every changed value.
Output: outputs/52_trusted_verification.csv      Run: python scripts/52_verify_trusted.py   (from TASK 4/)
"""
import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
db = sqlite3.connect(ROOT / "data" / "trusted" / "amira_trusted.sqlite")
ref = {r["metric"]: float(r["sql_value"]) for r in csv.DictReader(open(OUT / "40_verification.csv", encoding="utf-8"))}


def q(sql):
    return db.execute(sql).fetchone()[0]


checks = [  # (name, value from clean layer, expected)
    ("net_sales_live", q("SELECT ROUND(SUM(total),2) FROM clean_invoices WHERE is_live = 1"), ref["net_sales_live"]),
    ("treasury_true_sum", q("SELECT ROUND(SUM(amount),2) FROM clean_treasury_additions"), ref["treasury_true_sum"]),
    ("off_invoice_money_p2", q("SELECT ROUND(SUM(amount),2) FROM clean_treasury_additions WHERE is_off_invoice_collection = 1"),
     ref["off_invoice_money_p2"]),
    ("cash_overage_sum", q("SELECT ROUND(SUM(amount),2) FROM clean_treasury_additions WHERE class = 'cash_overage'"),
     ref["cash_overage_sum"]),
    ("open_invoices_n", q("SELECT COUNT(*) FROM clean_invoices WHERE open_balance > 0.005"), ref["open_invoices_n"]),
    ("open_balance", q("SELECT ROUND(SUM(open_balance),2) FROM clean_invoices"), ref["open_balance"]),
    ("aging_15_plus", q("SELECT ROUND(SUM(open_balance),2) FROM clean_invoices WHERE aging_bucket IN ('15-30','30+')"),
     ref["aging_15_plus"]),
    ("aging_30_plus", q("SELECT ROUND(SUM(open_balance),2) FROM clean_invoices WHERE aging_bucket = '30+'"), ref["aging_30_plus"]),
    ("revenue_cost_known", q("SELECT ROUND(SUM(line_total),2) FROM clean_invoice_items WHERE is_live = 1 AND cost_known = 1"),
     ref["revenue_cost_known"]),
    ("gross_margin_known_pct", q("SELECT ROUND(100.0*SUM(gross_profit)/SUM(CASE WHEN cost_known=1 THEN line_total END),1) "
                                 "FROM clean_invoice_items WHERE is_live = 1"), ref["gross_margin_known_pct"]),
    ("mart_daily_sales_total", q("SELECT ROUND(SUM(invoiced_sales),2) FROM mart_daily"), ref["net_sales_live"]),
    ("mart_family_revenue_total", q("SELECT ROUND(SUM(revenue),2) FROM mart_family"),
     q("SELECT ROUND(SUM(line_total),2) FROM staging_invoice_items s JOIN staging_invoices i ON i.id = s.invoice_id "
       "WHERE i.status <> 'CANCELLED'")),
    # repair-log completeness: every changed value has exactly one log entry, and the log rebuilds the clean value
    ("treasury_changed_rows_vs_log", q("SELECT COUNT(*) FROM clean_treasury_additions WHERE ABS(amount - amount_original) > 0.005"),
     q("SELECT COUNT(DISTINCT row_id) FROM clean_repair_log WHERE table_name='treasury_additions' AND column_name='amount'")),
    ("treasury_rebuilt_from_log", q("""
        SELECT ROUND(SUM(COALESCE(CAST(l.after_value AS REAL), t.amount_original)),2)
        FROM clean_treasury_additions t LEFT JOIN clean_repair_log l
          ON l.table_name='treasury_additions' AND l.column_name='amount' AND l.row_id = CAST(t.id AS TEXT)"""),
     ref["treasury_true_sum"]),
    ("cost_null_rows_vs_log", q("SELECT COUNT(*) FROM clean_invoice_items WHERE unit_cost_clean IS NULL"),
     q("SELECT COUNT(*) FROM clean_repair_log WHERE rule_id='R03_cost_unknown'")),
    ("renamed_lines_vs_log", q("SELECT COUNT(*) FROM clean_invoice_items WHERE canonical_name <> product_name"),
     q("SELECT COUNT(*) FROM clean_repair_log WHERE rule_id LIKE 'R04_%'")),
    ("customers_phone_left_fake", q("SELECT COUNT(*) FROM clean_customers WHERE phone IS NOT NULL AND flag_phone_placeholder = 1"), 0),
    ("rows_deleted_invoices", q("SELECT (SELECT COUNT(*) FROM staging_invoices) - (SELECT COUNT(*) FROM clean_invoices)"), 0),
    ("rows_deleted_items", q("SELECT (SELECT COUNT(*) FROM staging_invoice_items) - (SELECT COUNT(*) FROM clean_invoice_items)"), 0),
    ("rows_deleted_treasury", q("SELECT (SELECT COUNT(*) FROM staging_treasury_additions) - (SELECT COUNT(*) FROM clean_treasury_additions)"), 0),
    ("historical_totals_untouched", q("SELECT COUNT(*) FROM clean_invoices c JOIN staging_invoices s ON s.id = c.id "
                                      "WHERE ABS(c.total - s.total) > 0.001"), 0),
    ("historical_prices_untouched", q("SELECT COUNT(*) FROM clean_invoice_items c JOIN staging_invoice_items s ON s.id = c.id "
                                      "WHERE ABS(c.unit_sale_price - s.unit_sale_price) > 0.001 OR c.product_name <> s.product_name"), 0),
]
rows, ok = [], 0
for name, got, exp in checks:
    m = got is not None and abs(float(got) - float(exp)) <= 0.011
    ok += m
    rows.append({"check": name, "trusted_layer": got, "expected": exp, "match": m})
    print(f"{'OK ' if m else 'XX '} {name:30} got={got} expected={exp}")
with open(OUT / "52_trusted_verification.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(f"\n{ok}/{len(rows)} trusted-layer checks pass")
