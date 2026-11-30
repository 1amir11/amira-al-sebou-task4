-- Action Center: decisions layer (schema ops), on top of the trusted layer.
-- Run after sql/trusted_layer.sql, from TASK 4/:   psql -d amira -v ON_ERROR_STOP=1 -f sql/ops_schema.sql
-- Rules:
--   * The shop's own tables (public.*) and the trusted layer (clean.*, mart.*) are never written to.
--   * Every decision is a new row (append-only). The latest row per key is the current state, so the history stays.
--   * Each problem has a queue view (what is still open) and one row in ops.v_scoreboard (the counter that goes down).
-- Re-running this file keeps the decisions already recorded (CREATE ... IF NOT EXISTS) and only rebuilds the views.

CREATE SCHEMA IF NOT EXISTS ops;

-- ---------------------------------------------------------------- decision tables
-- P5: follow-up on open balances
CREATE TABLE IF NOT EXISTS ops.collection_actions (
  id            bigserial PRIMARY KEY,
  invoice_id    integer     NOT NULL,
  action        text        NOT NULL CHECK (action IN ('remind', 'promised', 'collected', 'dispute', 'reopen')),
  promised_date date,
  note          text,
  actor         text        NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  executed_at   timestamptz,          -- set by n8n when a 'remind' was actually sent
  executed_by   text
);

-- P8: the cost of a product, entered once per canonical name, applies to every line with that name
CREATE TABLE IF NOT EXISTS ops.product_costs (
  id             bigserial PRIMARY KEY,
  canonical_name text        NOT NULL,
  unit_cost      numeric     NOT NULL CHECK (unit_cost > 0),
  note           text,
  actor          text        NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now()
);

-- P3: the owner's review of money edits that went through without approval
CREATE TABLE IF NOT EXISTS ops.edit_reviews (
  id         bigserial PRIMARY KEY,
  audit_id   integer     NOT NULL,
  decision   text        NOT NULL CHECK (decision IN ('approve', 'reject', 'ask')),
  note       text,
  actor      text        NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- P2: what each treasury line "balance of an order" (money with no invoice) really was
CREATE TABLE IF NOT EXISTS ops.offinvoice_resolutions (
  id                   bigserial PRIMARY KEY,
  treasury_addition_id integer     NOT NULL,
  decision             text        NOT NULL CHECK (decision IN ('link_invoice', 'needs_invoice', 'not_a_sale')),
  invoice_id           integer,                         -- for link_invoice
  customer_name        text,                            -- for needs_invoice (draft invoice to be created)
  note                 text,
  actor                text        NOT NULL,
  created_at           timestamptz NOT NULL DEFAULT now(),
  executed_at          timestamptz,                     -- set when the invoice was created in the shop system
  CHECK (decision <> 'link_invoice' OR invoice_id IS NOT NULL)
);

-- P9: product names the model was not sure about (outputs/50_product_review.csv)
CREATE TABLE IF NOT EXISTS ops.name_review_queue (
  product_name      text PRIMARY KEY,
  closest_canonical text,
  cosine            numeric,
  n_lines           integer
);
CREATE TABLE IF NOT EXISTS ops.name_reviews (
  id           bigserial PRIMARY KEY,
  product_name text        NOT NULL,
  decision     text        NOT NULL CHECK (decision IN ('same', 'different')),
  actor        text        NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now()
);

-- Load the review queue once (it comes from the cleaning step, not from a decision)
CREATE TEMP TABLE _nrq (product_name text, closest_canonical text, cosine numeric, n_lines integer);
\copy _nrq FROM 'outputs/50_product_review.csv' CSV HEADER ENCODING 'UTF8'
INSERT INTO ops.name_review_queue SELECT * FROM _nrq ON CONFLICT (product_name) DO NOTHING;
DROP TABLE _nrq;

-- ---------------------------------------------------------------- latest decision per key
CREATE OR REPLACE VIEW ops.v_collection_latest AS
SELECT DISTINCT ON (invoice_id) * FROM ops.collection_actions ORDER BY invoice_id, created_at DESC, id DESC;

CREATE OR REPLACE VIEW ops.v_cost_latest AS
SELECT DISTINCT ON (canonical_name) * FROM ops.product_costs ORDER BY canonical_name, created_at DESC, id DESC;

CREATE OR REPLACE VIEW ops.v_edit_latest AS
SELECT DISTINCT ON (audit_id) * FROM ops.edit_reviews ORDER BY audit_id, created_at DESC, id DESC;

CREATE OR REPLACE VIEW ops.v_offinvoice_latest AS
SELECT DISTINCT ON (treasury_addition_id) * FROM ops.offinvoice_resolutions ORDER BY treasury_addition_id, created_at DESC, id DESC;

CREATE OR REPLACE VIEW ops.v_name_latest AS
SELECT DISTINCT ON (product_name) * FROM ops.name_reviews ORDER BY product_name, created_at DESC, id DESC;

-- ---------------------------------------------------------------- P5 collection queue
-- Priority: the older the invoice the sooner it is called; inside the same stage, the bigger balance first.
-- as_of = the last day in the data (2026-11-21) so the demo matches the analysis; in production use current_date.
CREATE OR REPLACE VIEW ops.v_collection_queue AS
WITH base AS (
  SELECT o.id AS invoice_id, o.number, o.day_local, o.rep, o.customer_id, c.name AS customer_name,
         o.total, o.paid_from_payments, o.open_balance,
         (DATE '2026-11-21' - o.day_local) AS age_days
  FROM mart.open_invoices o
  LEFT JOIN clean.customers c ON c.id = o.customer_id
)
SELECT b.*,
       CASE WHEN b.age_days > 14 THEN 'call' WHEN b.age_days >= 7 THEN 'day7' WHEN b.age_days >= 3 THEN 'day3' ELSE 'new' END AS stage,
       l.action AS last_action, l.promised_date, l.note AS last_note, l.actor AS last_actor, l.created_at AS last_at,
       l.executed_at AS reminder_sent_at,
       CASE WHEN l.action = 'collected' THEN 'closed'
            WHEN l.action = 'dispute'   THEN 'dispute'
            WHEN l.action = 'promised' AND l.promised_date >= DATE '2026-11-21' THEN 'waiting'
            ELSE 'to_do' END AS status
FROM base b LEFT JOIN ops.v_collection_latest l ON l.invoice_id = b.invoice_id;

-- ---------------------------------------------------------------- P8 cost queue + live coverage
-- effective name: when the owner said a name is "the same" as its closest canonical name (P9), the line takes that name.
-- A line is "covered" when the shop recorded its cost, or when the owner entered a cost for its effective name.
CREATE OR REPLACE VIEW ops.v_items_costed AS
WITH named AS (
  SELECT ii.*, COALESCE(CASE WHEN nl.decision = 'same' THEN q.closest_canonical END, ii.canonical_name) AS effective_name
  FROM clean.invoice_items ii
  LEFT JOIN ops.name_review_queue q ON q.product_name = ii.canonical_name
  LEFT JOIN ops.v_name_latest nl ON nl.product_name = q.product_name
)
SELECT n.id, n.invoice_id, n.effective_name AS canonical_name, n.family, n.quantity, n.unit_sale_price, n.line_total,
       n.cost_known,
       CASE WHEN n.cost_known THEN n.unit_cost_clean ELSE oc.unit_cost END AS unit_cost_any,
       CASE WHEN n.cost_known THEN 'shop' WHEN oc.unit_cost IS NOT NULL THEN 'owner' END AS cost_source
FROM named n
JOIN clean.invoices i ON i.id = n.invoice_id AND i.is_live
LEFT JOIN ops.v_cost_latest oc ON oc.canonical_name = n.effective_name;

CREATE OR REPLACE VIEW ops.v_cost_queue AS
SELECT canonical_name, MIN(family) AS family,
       COUNT(*) AS lines, SUM(quantity) AS qty, SUM(line_total) AS revenue,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY unit_sale_price) AS median_price
FROM ops.v_items_costed
WHERE unit_cost_any IS NULL
GROUP BY canonical_name;

CREATE OR REPLACE VIEW ops.v_cost_coverage AS
SELECT SUM(line_total)                                                     AS revenue,
       SUM(line_total) FILTER (WHERE cost_known)                           AS revenue_shop_cost,
       SUM(line_total) FILTER (WHERE unit_cost_any IS NOT NULL)            AS revenue_any_cost,
       SUM(line_total) FILTER (WHERE unit_cost_any IS NOT NULL) / SUM(line_total) AS coverage_now,
       SUM(line_total) FILTER (WHERE cost_known) / SUM(line_total)         AS coverage_start,
       (SUM(line_total) FILTER (WHERE unit_cost_any IS NOT NULL) - SUM(quantity * unit_cost_any) FILTER (WHERE unit_cost_any IS NOT NULL))
         / NULLIF(SUM(line_total) FILTER (WHERE unit_cost_any IS NOT NULL), 0) AS margin_covered
FROM ops.v_items_costed;

-- ---------------------------------------------------------------- P3 edit review queue
-- Same money actions and the same rule as workflow 2: any delete/cancel, or a change >= 1,000 EGP, with no APPROVED request.
CREATE OR REPLACE VIEW ops.v_money_edits AS
WITH a AS (
  SELECT a.id AS audit_id, a.action, a.user_id, a.entity_type, a.entity_id, a.created_at, a.details::jsonb AS d
  FROM public.audit_logs a
  WHERE a.action IN ('treasury_addition_deleted','treasury_addition_updated','payment_deleted','payment_updated',
                     'expense_deleted','expense_updated','partner_transaction_deleted','partner_transaction_updated',
                     'invoice_deleted','invoice_cancelled')
    AND NOT EXISTS (SELECT 1 FROM public.approval_requests r
                    WHERE r.entity_type = a.entity_type AND r.entity_id::text = a.entity_id::text AND r.status = 'APPROVED')
)
SELECT audit_id, action, user_id, entity_type, entity_id, created_at,
       CASE WHEN action LIKE '%\_updated' AND d ? 'before'
            THEN COALESCE((d->'after'->>'amount')::numeric, 0) - COALESCE((d->'before'->>'amount')::numeric, 0)
            ELSE COALESCE((d->>'amount')::numeric, (d->>'total')::numeric, (d->>'paid_amount')::numeric, 0) END AS egp,
       COALESCE(d->>'reason', d->'before'->>'reason', d->>'cancel_reason', d->>'notes') AS reason,
       (action ~ '_(deleted|cancelled)$') AS is_removal
FROM a;

CREATE OR REPLACE VIEW ops.v_edit_queue AS
SELECT e.*, l.decision, l.note AS review_note, l.actor AS reviewer, l.created_at AS reviewed_at
FROM ops.v_money_edits e
LEFT JOIN ops.v_edit_latest l ON l.audit_id = e.audit_id
WHERE e.egp <> 0 AND (e.is_removal OR abs(e.egp) >= 1000);

-- ---------------------------------------------------------------- P2 money with no invoice
-- Suggested invoice = an open invoice whose balance equals the amount, created up to 30 days before the money came in.
CREATE OR REPLACE VIEW ops.v_offinvoice_queue AS
SELECT t.id AS treasury_addition_id, t.day_local, t.amount, t.method, t.reason, t.notes, t.class,
       (SELECT o.id FROM mart.open_invoices o
         WHERE abs(o.open_balance - t.amount) < 0.01 AND o.day_local BETWEEN t.day_local - 30 AND t.day_local
         ORDER BY t.day_local - o.day_local LIMIT 1) AS suggested_invoice_id,
       l.decision, l.invoice_id AS linked_invoice_id, l.customer_name, l.note AS resolution_note,
       l.actor AS resolved_by, l.created_at AS resolved_at, l.executed_at
FROM clean.treasury_additions t
LEFT JOIN ops.v_offinvoice_latest l ON l.treasury_addition_id = t.id
WHERE t.is_off_invoice_collection;

-- ---------------------------------------------------------------- P9 names
CREATE OR REPLACE VIEW ops.v_name_queue AS
SELECT q.*, l.decision, l.actor AS reviewer, l.created_at AS reviewed_at
FROM ops.name_review_queue q LEFT JOIN ops.v_name_latest l ON l.product_name = q.product_name;

-- ---------------------------------------------------------------- the scoreboard: one row per problem
CREATE OR REPLACE VIEW ops.v_scoreboard AS
SELECT 'P5' AS problem, 'Balances still to collect (EGP)' AS measure,
       (SELECT SUM(open_balance) FROM ops.v_collection_queue)                        AS at_start,
       (SELECT SUM(open_balance) FROM ops.v_collection_queue WHERE status <> 'closed') AS now_value,
       (SELECT COUNT(*) FROM ops.v_collection_queue WHERE status = 'to_do')           AS open_items
UNION ALL
SELECT 'P8', 'Revenue with a known cost (%)',
       (SELECT round(100 * coverage_start, 2) FROM ops.v_cost_coverage),
       (SELECT round(100 * coverage_now, 2)   FROM ops.v_cost_coverage),
       (SELECT COUNT(*) FROM ops.v_cost_queue)
UNION ALL
SELECT 'P3', 'Money edits not reviewed by the owner',
       (SELECT COUNT(*) FROM ops.v_edit_queue),
       (SELECT COUNT(*) FROM ops.v_edit_queue WHERE decision IS NULL OR decision = 'ask'),
       (SELECT COUNT(*) FROM ops.v_edit_queue WHERE decision IS NULL OR decision = 'ask')
UNION ALL
SELECT 'P2', 'Money with no invoice, unexplained (EGP)',
       (SELECT SUM(amount) FROM ops.v_offinvoice_queue),
       (SELECT COALESCE(SUM(amount), 0) FROM ops.v_offinvoice_queue WHERE decision IS NULL),
       (SELECT COUNT(*) FROM ops.v_offinvoice_queue WHERE decision IS NULL)
UNION ALL
SELECT 'P9', 'Product names waiting for a review',
       (SELECT COUNT(*) FROM ops.v_name_queue),
       (SELECT COUNT(*) FROM ops.v_name_queue WHERE decision IS NULL),
       (SELECT COUNT(*) FROM ops.v_name_queue WHERE decision IS NULL);

-- ---------------------------------------------------------------- dashboard sign-in (one PIN per role)
-- Own schema so the n8n reader (granted SELECT on ops) never sees it. Only a salted PBKDF2 hash is stored;
-- PINs are set with:  python app/server.py set-pin owner|admin|online_rep
CREATE SCHEMA IF NOT EXISTS app_auth;
CREATE TABLE IF NOT EXISTS app_auth.role_pins (
  role      text        PRIMARY KEY CHECK (role IN ('owner', 'admin', 'online_rep')),
  salt      bytea       NOT NULL,
  pin_hash  bytea       NOT NULL,
  set_at    timestamptz NOT NULL DEFAULT now()
);
