-- =====================================================================================================
-- Amira Al Sebou: Trusted Data Layer (S1)  |  PostgreSQL 14+
-- raw (public, restored dump, READ-ONLY) -> staging (views) -> clean (tables + flags) -> mart (views)
-- Rules: 0 rows deleted, historical invoice facts never overwritten, every changed value in clean.repair_log.
-- Mirror of scripts/51_build_trusted_layer.py (same rules R01..R10). Product names (R04) are computed by
-- scripts/50_product_names.py (local similarity model) and loaded with \copy into clean.product_name_map.
-- Status: written for PostgreSQL; executed logic verified in Python/SQLite (PostgreSQL not installed locally).
-- Run (from TASK 4/, after restoring the dump into an EMPTY database "amira"):  psql -d amira -f sql/trusted_layer.sql
-- =====================================================================================================
BEGIN;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS clean;
CREATE SCHEMA IF NOT EXISTS mart;

-- ---------------------------------------------------------------- staging: typed + local time, no changes
CREATE OR REPLACE VIEW staging.invoices AS
SELECT i.*, (i.created_at AT TIME ZONE 'Africa/Cairo')::date AS day_local, i.status <> 'CANCELLED' AS is_live
FROM public.invoices i;

CREATE OR REPLACE VIEW staging.treasury_events AS          -- every create/update of a treasury addition
SELECT a.id AS audit_id, a.entity_id::int AS addition_id, a.created_at, a.user_id,
       CASE a.action WHEN 'treasury_addition_created' THEN (a.details::jsonb ->> 'amount')::numeric(12,2)
                     ELSE (a.details::jsonb -> 'after' ->> 'amount')::numeric(12,2) END AS amount
FROM public.audit_logs a
WHERE a.action IN ('treasury_addition_created', 'treasury_addition_updated');

-- ---------------------------------------------------------------- clean.repair_log
DROP TABLE IF EXISTS clean.repair_log;
CREATE TABLE clean.repair_log (
  repair_id    bigserial PRIMARY KEY,
  table_name   text NOT NULL,
  row_id       text NOT NULL,
  column_name  text NOT NULL,
  before_value text,
  after_value  text,
  rule_id      text NOT NULL,
  evidence     text,
  confidence   numeric(4,3) NOT NULL DEFAULT 1,
  kind         text NOT NULL CHECK (kind IN ('repair', 'flag')),
  repaired_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- R01/R02 treasury: true amount from audit
DROP TABLE IF EXISTS clean.treasury_additions;
CREATE TABLE clean.treasury_additions AS
WITH last_ev AS (
  SELECT DISTINCT ON (addition_id) addition_id, audit_id, amount
  FROM staging.treasury_events ORDER BY addition_id, created_at DESC, audit_id DESC)
SELECT t.id, t.method, t.reason, t.notes, t.branch_id, t.created_by_id, t.created_at,
       (t.created_at AT TIME ZONE 'Africa/Cairo')::date AS day_local,
       t.amount            AS amount_original,
       COALESCE(e.amount, t.amount) AS amount,
       e.audit_id          AS evidence_audit_id,
       t.amount >= 1000000 AS flag_outlier_original,
       CASE
         WHEN concat_ws(' ', t.reason, t.notes) ~ 'رصيد اول' THEN 'opening_balance'
         WHEN concat_ws(' ', t.reason, t.notes) ~ 'غير مسجل' THEN 'collection_off_system_invoice'
         WHEN concat_ws(' ', t.reason, t.notes) ~ 'دعم|سلف|مصنع|تحويل من|من حساب (?!اوردر)' THEN 'owner_funding_or_transfer'
         WHEN concat_ws(' ', t.reason, t.notes) ~ 'زياد' THEN 'cash_overage'
         WHEN concat_ws(' ', t.reason, t.notes) ~ 'باقي|بافي|تحصيل|تحصل|سداد|اورد|فاتور|بواليس|تزويد' THEN 'order_balance_collection'
         ELSE 'small_sale_off_invoice' END AS class
FROM public.treasury_additions t
LEFT JOIN last_ev e ON e.addition_id = t.id;
ALTER TABLE clean.treasury_additions ADD PRIMARY KEY (id);
ALTER TABLE clean.treasury_additions ADD COLUMN is_off_invoice_collection boolean;
UPDATE clean.treasury_additions
   SET is_off_invoice_collection = class IN ('order_balance_collection', 'small_sale_off_invoice', 'collection_off_system_invoice');

INSERT INTO clean.repair_log (table_name, row_id, column_name, before_value, after_value, rule_id, evidence, confidence, kind)
SELECT 'treasury_additions', id::text, 'amount', amount_original::text, amount::text,
       CASE WHEN flag_outlier_original THEN 'R02_treasury_outlier_from_audit' ELSE 'R01_treasury_from_audit' END,
       'audit_logs.id=' || evidence_audit_id, 1, 'repair'
FROM clean.treasury_additions WHERE amount <> amount_original;

INSERT INTO clean.repair_log (table_name, row_id, column_name, before_value, after_value, rule_id, evidence, confidence, kind)
SELECT 'treasury_additions', id::text, 'is_off_invoice_collection', NULL, 'true', 'R10_off_invoice',
       'class=' || class || ': money received with no invoice_id (P2)', 0.9, 'flag'
FROM clean.treasury_additions WHERE is_off_invoice_collection;

-- ---------------------------------------------------------------- sales people (R07)
DROP TABLE IF EXISTS clean.sales_people;
CREATE TABLE clean.sales_people AS
SELECT s.id, trim(s.name) AS name, s.branch_id, s.active, s.archived, trim(s.name) ~ 'السبوع' AS is_shop_account
FROM public.sales_people s;
INSERT INTO clean.repair_log (table_name, row_id, column_name, before_value, after_value, rule_id, evidence, kind)
SELECT 'sales_people', id::text, 'is_shop_account', NULL, 'true', 'R07_shop_account', 'shop name used as a rep', 'flag'
FROM clean.sales_people WHERE is_shop_account;

-- ---------------------------------------------------------------- invoices (R08, R09) — totals untouched
DROP TABLE IF EXISTS clean.invoices;
CREATE TABLE clean.invoices AS
WITH p AS (SELECT invoice_id, SUM(amount) AS paid FROM public.payments GROUP BY invoice_id)
SELECT i.id, i.number, i.customer_id, i.sales_person_id, s.name AS rep, s.is_shop_account AS rep_is_shop_account,
       i.status, i.is_live, i.created_at, i.day_local, i.subtotal, i.discount_amount, i.shipping_price, i.total,
       i.paid_amount, i.remaining_amount, COALESCE(p.paid, 0) AS paid_from_payments,
       CASE WHEN i.is_live THEN GREATEST(i.total - COALESCE(p.paid, 0), 0) ELSE 0 END AS open_balance,
       i.payment_status::text AS payment_status_original,
       CASE WHEN i.remaining_amount <= 0.005 THEN 'PAID' WHEN i.paid_amount <= 0.005 THEN 'UNPAID' ELSE 'PARTIAL' END AS payment_status,
       (NOT i.is_live AND i.paid_amount > 0) AS flag_cancelled_money_kept
FROM staging.invoices i
LEFT JOIN p ON p.invoice_id = i.id
LEFT JOIN clean.sales_people s ON s.id = i.sales_person_id;
ALTER TABLE clean.invoices ADD PRIMARY KEY (id);

INSERT INTO clean.repair_log (table_name, row_id, column_name, before_value, after_value, rule_id, evidence, kind)
SELECT 'invoices', id::text, 'payment_status', payment_status_original, payment_status, 'R08_payment_status',
       'paid_amount=' || paid_amount || ', remaining=' || remaining_amount, 'repair'
FROM clean.invoices WHERE payment_status <> payment_status_original;
INSERT INTO clean.repair_log (table_name, row_id, column_name, before_value, after_value, rule_id, evidence, kind)
SELECT 'invoices', id::text, 'flag_cancelled_money_kept', NULL, paid_amount::text, 'R09_cancelled_paid',
       'CANCELLED but paid_amount > 0 (refund not recorded, P7)', 'flag'
FROM clean.invoices WHERE flag_cancelled_money_kept;

-- ---------------------------------------------------------------- invoice items (R03, R04)
DROP TABLE IF EXISTS clean.product_name_map;
CREATE TABLE clean.product_name_map (
  product_name text PRIMARY KEY, canonical_name text NOT NULL, family text, colours text,
  method text NOT NULL, confidence numeric(4,3) NOT NULL);
-- Run psql from the TASK 4/ folder so this relative path resolves (779 rows, one per raw product name).
\copy clean.product_name_map FROM 'outputs/50_product_name_map_pg.csv' CSV HEADER ENCODING 'UTF8'

DROP TABLE IF EXISTS clean.invoice_items;
CREATE TABLE clean.invoice_items AS
SELECT ii.id, ii.invoice_id, ii.product_id, ii.product_name, ii.quantity, ii.unit_sale_price, ii.line_total,
       ii.unit_cost_price,                                                -- original, kept
       COALESCE(m.canonical_name, ii.product_name) AS canonical_name,
       COALESCE(m.family, 'other') AS family, m.colours, m.method AS name_method, m.confidence AS name_confidence,
       ii.unit_cost_price > 0 AS cost_known,
       NULLIF(ii.unit_cost_price, 0) AS unit_cost_clean,                  -- 0 = unknown, not free
       ii.quantity * NULLIF(ii.unit_cost_price, 0) AS cost_total,
       ii.line_total - ii.quantity * NULLIF(ii.unit_cost_price, 0) AS gross_profit,
       ii.unit_sale_price <= 0 AS flag_price_zero,
       ii.unit_cost_price > 0 AND ii.unit_sale_price < ii.unit_cost_price AS flag_below_cost,
       ii.price_review_status = 'pending' AS flag_price_review_pending
FROM public.invoice_items ii
LEFT JOIN clean.product_name_map m ON m.product_name = ii.product_name;
ALTER TABLE clean.invoice_items ADD PRIMARY KEY (id);

INSERT INTO clean.repair_log (table_name, row_id, column_name, before_value, after_value, rule_id, evidence, kind)
SELECT 'invoice_items', id::text, 'unit_cost_clean', unit_cost_price::text, NULL, 'R03_cost_unknown',
       'unit_cost_price = 0, no product_id: unknown, excluded from margin', 'repair'
FROM clean.invoice_items WHERE NOT cost_known;
INSERT INTO clean.repair_log (table_name, row_id, column_name, before_value, after_value, rule_id, evidence, confidence, kind)
SELECT 'invoice_items', id::text, 'canonical_name', product_name, canonical_name, 'R04_product_' || name_method,
       'local char-ngram TF-IDF cosine + attribute/token guards', name_confidence, 'repair'
FROM clean.invoice_items WHERE name_method IS NOT NULL AND name_method <> 'canonical';

-- ---------------------------------------------------------------- customers (R06): placeholders -> NULL + flag
DROP TABLE IF EXISTS clean.customers;
CREATE TABLE clean.customers AS
SELECT c.id, c.name, c.notes, c.archived, c.created_at,
       c.phone AS phone_original, c.email AS email_original,
       (c.phone <> '' AND regexp_replace(c.phone, '[\s-]', '', 'g') !~ '^\+?(20)?0?1[0125][0-9]{8}$') AS flag_phone_placeholder,
       (c.email <> '' AND (c.email ~ '\.invalid$' OR c.email !~ '@' OR upper(c.email) = 'N/A'))      AS flag_email_placeholder
FROM public.customers c;
ALTER TABLE clean.customers ADD COLUMN phone text, ADD COLUMN email text;
UPDATE clean.customers SET phone = CASE WHEN flag_phone_placeholder OR phone_original = '' THEN NULL ELSE phone_original END,
                           email = CASE WHEN flag_email_placeholder OR email_original = '' THEN NULL ELSE email_original END;
INSERT INTO clean.repair_log (table_name, row_id, column_name, before_value, after_value, rule_id, evidence, kind)
SELECT 'customers', id::text, 'phone', phone_original, NULL, 'R06_phone_placeholder', 'not a real Egyptian mobile', 'repair'
FROM clean.customers WHERE flag_phone_placeholder
UNION ALL
SELECT 'customers', id::text, 'email', email_original, NULL, 'R06_email_placeholder', 'example.invalid / N/A / no @', 'repair'
FROM clean.customers WHERE flag_email_placeholder;

-- ---------------------------------------------------------------- expenses: taxonomy (same order as 34_expense_taxonomy.py)
DROP TABLE IF EXISTS clean.expenses;
CREATE TABLE clean.expenses AS
SELECT e.*, (e.created_at AT TIME ZONE 'Africa/Cairo')::date AS day_local,
       CASE
         WHEN x ~ 'استرجاع|مرتجع|ارجاع' THEN 'customer_refund'
         WHEN x ~ 'عجز' THEN 'cash_shortfall'
         WHEN x ~ 'مسحوبات' THEN 'owner_drawings'
         WHEN x ~ 'كهرباء|قسط|تكي?يف|ايجار|إيجار|عوني|مياه|انترنت|نت ' THEN 'utilities_installments'
         WHEN x ~ 'قبض|مرتب|راتب|يوميه|يومية|بونص|بونس' THEN 'payroll'
         WHEN x ~ 'شحن|بريد|توصيل|مندوب شحن' THEN 'shipping_delivery'
         WHEN x ~ 'من حساب|تصفي|خالص|تحت\s+حساب|^حساب|متبقي' THEN 'supplier_account_payment'
         WHEN x ~ 'سوداني|شيكولا|شوكل|كونكريت|تل|تول|شمع|سبح|كرات?ين|كياس|اسكوتش|سولتب|شنط|مصاحف|حمص|ملبس|ستان|شريط|فيونك|جبس|كريستال|اقلام|ورق|طباعه|لزق|علب|استيكر|مكرميه|خشب|توب|شفون|طار|استند|بوكس|ليزر|جلد|حلقات|صني' THEN 'materials_purchase'
         WHEN x ~ 'ضياف|اكل|غدا|فطار|شاي' THEN 'hospitality'
         ELSE 'other' END AS category
FROM public.expenses e, LATERAL (SELECT trim(concat_ws(' ', trim(e.reason), trim(e.notes))) AS x) t;

-- ---------------------------------------------------------------- mart (views for the dashboard)
CREATE OR REPLACE VIEW mart.daily AS
WITH d AS (SELECT generate_series(DATE '2026-10-09', DATE '2026-11-21', INTERVAL '1 day')::date AS day)
SELECT d.day,
  COALESCE((SELECT SUM(total) FROM clean.invoices i WHERE i.is_live AND i.day_local = d.day), 0) AS invoiced_sales,
  COALESCE((SELECT SUM(amount) FROM public.payments p WHERE (p.paid_at AT TIME ZONE 'Africa/Cairo')::date = d.day), 0) AS collected_on_invoices,
  COALESCE((SELECT SUM(amount) FROM clean.treasury_additions t WHERE t.is_off_invoice_collection AND t.day_local = d.day), 0) AS collected_off_invoice,
  COALESCE((SELECT SUM(amount) FROM clean.expenses e WHERE e.day_local = d.day), 0) AS expenses
FROM d;

CREATE OR REPLACE VIEW mart.open_invoices AS
SELECT id, number, day_local, rep, customer_id, total, paid_from_payments, open_balance,
       (TIMESTAMPTZ '2026-11-21 23:59 Africa/Cairo' - created_at) AS age,
       CASE WHEN EXTRACT(DAY FROM TIMESTAMPTZ '2026-11-21 23:59 Africa/Cairo' - created_at) <= 7  THEN '0-7'
            WHEN EXTRACT(DAY FROM TIMESTAMPTZ '2026-11-21 23:59 Africa/Cairo' - created_at) <= 14 THEN '8-14'
            WHEN EXTRACT(DAY FROM TIMESTAMPTZ '2026-11-21 23:59 Africa/Cairo' - created_at) <= 30 THEN '15-30'
            ELSE '30+' END AS aging_bucket
FROM clean.invoices WHERE is_live AND open_balance > 0.005;

CREATE OR REPLACE VIEW mart.family AS
SELECT CASE WHEN ii.family LIKE 'other%' THEN 'other' ELSE ii.family END AS family,
       COUNT(*) AS lines, SUM(ii.line_total) AS revenue,
       SUM(ii.line_total) FILTER (WHERE ii.cost_known) AS revenue_cost_known,
       SUM(ii.gross_profit) AS gross_profit_known,
       SUM(ii.line_total) FILTER (WHERE ii.cost_known) / NULLIF(SUM(ii.line_total), 0) AS cost_coverage,
       SUM(ii.gross_profit) / NULLIF(SUM(ii.line_total) FILTER (WHERE ii.cost_known), 0) AS gross_margin_known
FROM clean.invoice_items ii JOIN clean.invoices i ON i.id = ii.invoice_id AND i.is_live
GROUP BY 1;

CREATE OR REPLACE VIEW mart.reps AS
SELECT rep, rep_is_shop_account, COUNT(*) AS invoices, SUM(total) AS sales, SUM(open_balance) AS open_balance,
       SUM(total) / SUM(SUM(total)) OVER () AS share
FROM clean.invoices WHERE is_live GROUP BY rep, rep_is_shop_account;

-- ---------------------------------------------------------------- guard used by the nightly n8n data-trust check
CREATE OR REPLACE VIEW mart.dq_guard AS
SELECT 'treasury_amount_differs_from_audit' AS check_id, COUNT(*) AS violations
  FROM public.treasury_additions t
  JOIN (SELECT DISTINCT ON (addition_id) addition_id, amount FROM staging.treasury_events
        ORDER BY addition_id, created_at DESC, audit_id DESC) e ON e.addition_id = t.id
 WHERE t.amount <> e.amount
UNION ALL SELECT 'item_without_cost', COUNT(*) FROM public.invoice_items WHERE unit_cost_price = 0
UNION ALL SELECT 'money_delete_without_approval', COUNT(*) FROM public.audit_logs a
 WHERE a.action LIKE '%\_deleted' AND NOT EXISTS (SELECT 1 FROM public.approval_requests r
       WHERE r.entity_type = a.entity_type AND r.entity_id::text = a.entity_id::text AND r.status = 'APPROVED')
UNION ALL SELECT 'treasury_addition_without_invoice', COUNT(*) FROM clean.treasury_additions WHERE is_off_invoice_collection;

-- sanity: no table lost rows
DO $$ BEGIN
  IF (SELECT COUNT(*) FROM clean.invoices) <> (SELECT COUNT(*) FROM public.invoices)
  OR (SELECT COUNT(*) FROM clean.invoice_items) <> (SELECT COUNT(*) FROM public.invoice_items)
  OR (SELECT COUNT(*) FROM clean.treasury_additions) <> (SELECT COUNT(*) FROM public.treasury_additions)
  OR (SELECT COUNT(*) FROM clean.customers) <> (SELECT COUNT(*) FROM public.customers)
  THEN RAISE EXCEPTION 'clean layer row count differs from raw: nothing may be deleted'; END IF;
END $$;
COMMIT;
