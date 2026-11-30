"""Phase 4: verify every headline number through a SECOND code path.

Path 1 = pandas scripts (11, 30, 33). Path 2 = this file: plain SQL on an in-memory SQLite copy of data/extracted.
Different engine, different logic where possible (e.g. open balance = total - SUM(payments), not remaining_amount;
treasury truth = last audit event per entity via window function).
Output: outputs/40_verification.csv (metric, pandas_value, sql_value, match)
Run: python scripts/40_verify_sql.py   (from TASK 4/)
"""
import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EX, OUT = ROOT / "data" / "extracted", ROOT / "outputs"

# Values produced by the pandas path (docs/02_DATA.md, docs/03_PROBLEMS.md)
PANDAS = {
    "net_sales_live": 1045974.22,
    "treasury_true_sum": 246897.50,
    "treasury_table_sum": 3214982.42,
    "off_invoice_money_p2": 142830.00,
    "money_edits_total": 178,
    "money_edits_user3": 159,
    "cash_overage_sum": 18132.50,
    "cash_shortfall_sum": 2175.00,
    "open_invoices_n": 49,
    "open_balance": 122226.72,
    "aging_15_plus": 54925.00,
    "aging_30_plus": 23860.00,
    "revenue_cost_known": 485459.50,
    "gross_margin_known_pct": 35.4,
    "distinct_line_names": 766,
    "nour_share_pct": 51.1,
    "daily_sales_cv": 0.91,
    "cancelled_money_kept": 2300.00,
}

db = sqlite3.connect(":memory:")
for f in EX.glob("*.csv"):
    with open(f, encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    cols = ", ".join(f'"{c}"' for c in rows[0])
    db.execute(f'CREATE TABLE "{f.stem}" ({cols})')
    db.executemany(f'INSERT INTO "{f.stem}" VALUES ({", ".join("?" * len(rows[0]))})',
                   [[None if v == "" else v for v in r] for r in rows[1:]])


def q(sql):
    return db.execute(sql).fetchone()[0]


LIVE = "status <> 'CANCELLED'"
# Cairo local time: EEST (+3) until 2026-10-29 21:00 UTC, then EET (+2)
LOCAL = ("datetime(substr({c},1,19), CASE WHEN substr({c},1,19) < '2026-10-29 21:00:00' "
         "THEN '+3 hours' ELSE '+2 hours' END)")

SQL = {
    "net_sales_live": f"SELECT ROUND(SUM(CAST(total AS REAL)),2) FROM invoices WHERE {LIVE}",
    # last audit event per treasury addition (created or updated), amount from JSON
    "treasury_true_sum": """
        WITH ev AS (
          SELECT entity_id,
                 CASE action WHEN 'treasury_addition_created' THEN json_extract(details,'$.amount')
                             ELSE json_extract(details,'$.after.amount') END AS amt,
                 ROW_NUMBER() OVER (PARTITION BY entity_id ORDER BY created_at DESC, CAST(id AS INT) DESC) AS rn
          FROM audit_logs WHERE action IN ('treasury_addition_created','treasury_addition_updated'))
        SELECT ROUND(SUM(ev.amt),2) FROM ev JOIN treasury_additions t ON t.id = ev.entity_id WHERE rn = 1""",
    "treasury_table_sum": "SELECT ROUND(SUM(CAST(amount AS REAL)),2) FROM treasury_additions",
    # P2 with LIKE instead of regex: everything that is not opening balance / funding / overage
    "off_invoice_money_p2": """
        WITH ev AS (
          SELECT entity_id,
                 CASE action WHEN 'treasury_addition_created' THEN json_extract(details,'$.amount')
                             ELSE json_extract(details,'$.after.amount') END AS amt,
                 ROW_NUMBER() OVER (PARTITION BY entity_id ORDER BY created_at DESC, CAST(id AS INT) DESC) AS rn
          FROM audit_logs WHERE action IN ('treasury_addition_created','treasury_addition_updated'))
        SELECT ROUND(SUM(ev.amt),2) FROM ev JOIN treasury_additions t ON t.id = ev.entity_id
        WHERE rn = 1
          AND (t.reason || ' ' || COALESCE(t.notes,'')) NOT LIKE '%رصيد اول%'
          AND (t.reason || ' ' || COALESCE(t.notes,'')) NOT LIKE '%زياد%'
          AND (t.reason || ' ' || COALESCE(t.notes,'')) NOT LIKE '%دعم%'
          AND (t.reason || ' ' || COALESCE(t.notes,'')) NOT LIKE '%سلف%'
          AND (t.reason || ' ' || COALESCE(t.notes,'')) NOT LIKE '%مصنع%'
          AND (t.reason || ' ' || COALESCE(t.notes,'')) NOT LIKE '%تحويل من%'
          AND NOT ((t.reason || ' ' || COALESCE(t.notes,'')) LIKE '%من حساب %'
                   AND (t.reason || ' ' || COALESCE(t.notes,'')) NOT LIKE '%من حساب اوردر%')""",
    "money_edits_total": """
        SELECT COUNT(*) FROM audit_logs WHERE
          (action IN ('treasury_addition_deleted','payment_deleted','expense_deleted','partner_transaction_deleted','invoice_deleted')
           AND COALESCE(json_extract(details,'$.amount'), json_extract(details,'$.total'), 0) <> 0)
          OR (action = 'invoice_cancelled' AND json_extract(details,'$.paid_amount') <> 0)
          OR (action IN ('treasury_addition_updated','payment_updated','expense_updated','partner_transaction_updated')
              AND json_extract(details,'$.after.amount') <> json_extract(details,'$.before.amount'))""",
    "money_edits_user3": """
        SELECT COUNT(*) FROM audit_logs WHERE user_id = '3' AND (
          (action IN ('treasury_addition_deleted','payment_deleted','expense_deleted','partner_transaction_deleted','invoice_deleted')
           AND COALESCE(json_extract(details,'$.amount'), json_extract(details,'$.total'), 0) <> 0)
          OR (action = 'invoice_cancelled' AND json_extract(details,'$.paid_amount') <> 0)
          OR (action IN ('treasury_addition_updated','payment_updated','expense_updated','partner_transaction_updated')
              AND json_extract(details,'$.after.amount') <> json_extract(details,'$.before.amount')))""",
    "cash_overage_sum": """
        WITH ev AS (
          SELECT entity_id,
                 CASE action WHEN 'treasury_addition_created' THEN json_extract(details,'$.amount')
                             ELSE json_extract(details,'$.after.amount') END AS amt,
                 ROW_NUMBER() OVER (PARTITION BY entity_id ORDER BY created_at DESC, CAST(id AS INT) DESC) AS rn
          FROM audit_logs WHERE action IN ('treasury_addition_created','treasury_addition_updated'))
        SELECT ROUND(SUM(ev.amt),2) FROM ev JOIN treasury_additions t ON t.id = ev.entity_id
        WHERE rn = 1 AND (t.reason || ' ' || COALESCE(t.notes,'')) LIKE '%زياد%'
          AND (t.reason || ' ' || COALESCE(t.notes,'')) NOT LIKE '%دعم%'""",
    "cash_shortfall_sum": "SELECT ROUND(SUM(CAST(amount AS REAL)),2) FROM expenses WHERE reason LIKE '%عجز%'",
    # open balance from payments, not from remaining_amount
    "open_invoices_n": f"""
        SELECT COUNT(*) FROM (SELECT i.id, CAST(i.total AS REAL) - COALESCE(SUM(CAST(p.amount AS REAL)),0) AS bal
          FROM invoices i LEFT JOIN payments p ON p.invoice_id = i.id WHERE i.{LIVE} GROUP BY i.id) WHERE bal > 0.005""",
    "open_balance": f"""
        SELECT ROUND(SUM(bal),2) FROM (SELECT i.id, CAST(i.total AS REAL) - COALESCE(SUM(CAST(p.amount AS REAL)),0) AS bal
          FROM invoices i LEFT JOIN payments p ON p.invoice_id = i.id WHERE i.{LIVE} GROUP BY i.id) WHERE bal > 0.005""",
    "aging_15_plus": f"""
        SELECT ROUND(SUM(bal),2) FROM (
          SELECT CAST(i.total AS REAL) - COALESCE(SUM(CAST(p.amount AS REAL)),0) AS bal,
                 CAST(julianday('2026-11-21 21:59:00') - julianday(substr(i.created_at,1,19)) AS INT) AS age
          FROM invoices i LEFT JOIN payments p ON p.invoice_id = i.id WHERE i.{LIVE} GROUP BY i.id)
        WHERE bal > 0.005 AND age >= 15""",
    "aging_30_plus": f"""
        SELECT ROUND(SUM(bal),2) FROM (
          SELECT CAST(i.total AS REAL) - COALESCE(SUM(CAST(p.amount AS REAL)),0) AS bal,
                 CAST(julianday('2026-11-21 21:59:00') - julianday(substr(i.created_at,1,19)) AS INT) AS age
          FROM invoices i LEFT JOIN payments p ON p.invoice_id = i.id WHERE i.{LIVE} GROUP BY i.id)
        WHERE bal > 0.005 AND age >= 31""",
    "revenue_cost_known": f"""
        SELECT ROUND(SUM(CAST(ii.line_total AS REAL)),2) FROM invoice_items ii JOIN invoices i ON i.id = ii.invoice_id
        WHERE i.{LIVE} AND CAST(ii.unit_cost_price AS REAL) > 0""",
    "gross_margin_known_pct": f"""
        SELECT ROUND(100.0 * (SUM(CAST(ii.line_total AS REAL)) - SUM(CAST(ii.quantity AS REAL) * CAST(ii.unit_cost_price AS REAL)))
                     / SUM(CAST(ii.line_total AS REAL)), 1)
        FROM invoice_items ii JOIN invoices i ON i.id = ii.invoice_id WHERE i.{LIVE} AND CAST(ii.unit_cost_price AS REAL) > 0""",
    "distinct_line_names": f"""
        SELECT COUNT(DISTINCT ii.product_name) FROM invoice_items ii JOIN invoices i ON i.id = ii.invoice_id WHERE i.{LIVE}""",
    "nour_share_pct": f"""
        SELECT ROUND(100.0 * SUM(CASE WHEN TRIM(s.name) = 'Nour' THEN CAST(i.total AS REAL) END) / SUM(CAST(i.total AS REAL)), 1)
        FROM invoices i JOIN sales_people s ON s.id = i.sales_person_id WHERE i.{LIVE}""",
    "daily_sales_cv": f"""
        WITH RECURSIVE cal(d) AS (SELECT '2026-10-09' UNION ALL SELECT date(d,'+1 day') FROM cal WHERE d < '2026-11-21'),
        s AS (SELECT date({LOCAL.format(c='created_at')}) AS d, SUM(CAST(total AS REAL)) AS v FROM invoices WHERE {LIVE} GROUP BY 1),
        x AS (SELECT COALESCE(s.v,0) AS v FROM cal LEFT JOIN s ON s.d = cal.d),
        m AS (SELECT AVG(v) AS mu, COUNT(*) AS n FROM x)
        SELECT ROUND(sqrt(SUM((v - mu) * (v - mu)) / (n - 1)) / mu, 2) FROM x, m""",
    "cancelled_money_kept": "SELECT ROUND(SUM(CAST(paid_amount AS REAL)),2) FROM invoices WHERE status = 'CANCELLED' AND CAST(paid_amount AS REAL) > 0",
}

rows, ok = [], 0
for k, pv in PANDAS.items():
    sv = q(SQL[k])
    match = sv is not None and abs(float(sv) - float(pv)) <= max(0.01, abs(pv) * 1e-9)
    ok += match
    rows.append({"metric": k, "pandas_value": pv, "sql_value": sv, "match": match})
    print(f"{'OK ' if match else 'XX '} {k:24} pandas={pv:>14,} sql={sv}")
with open(OUT / "40_verification.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(f"\n{ok}/{len(rows)} headline numbers match across pandas and SQL")
