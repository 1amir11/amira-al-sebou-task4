-- Run after sql/trusted_layer.sql:   psql -d amira -f sql/check_pg.sql
-- Every row must say OK. Expected values = the ones verified in Python/SQLite (scripts/52 + 61), 29 Nov 2026.
SELECT check_name, got, expected, CASE WHEN abs(got - expected) <= tol THEN 'OK' ELSE 'XX' END AS result
FROM (VALUES
  ('net sales (live invoices)',      (SELECT SUM(total) FROM clean.invoices WHERE is_live),                                   1045974.22, 0.01),
  ('live invoices',                  (SELECT COUNT(*) FROM clean.invoices WHERE is_live),                                          396,    0),
  ('off-invoice money',              (SELECT SUM(amount) FROM clean.treasury_additions WHERE is_off_invoice_collection),        142830.00, 0.01),
  ('treasury additions, true total', (SELECT SUM(amount) FROM clean.treasury_additions),                                       246897.50, 0.01),
  ('open balance',                   (SELECT SUM(open_balance) FROM clean.invoices WHERE is_live AND open_balance > 0.005),    122226.72, 0.01),
  ('open invoices',                  (SELECT COUNT(*) FROM clean.invoices WHERE is_live AND open_balance > 0.005),                  49,    0),
  ('cost coverage %',                (SELECT 100 * SUM(line_total) FILTER (WHERE cost_known) / SUM(line_total)
                                        FROM clean.invoice_items ii JOIN clean.invoices i ON i.id = ii.invoice_id AND i.is_live),  46.05, 0.01),
  ('bag revenue',                    (SELECT revenue FROM mart.family WHERE family = 'bag'),                                   551396.72, 0.01),
  ('product name map rows',          (SELECT COUNT(*) FROM clean.product_name_map),                                                779,    0),
  ('repair log rows',                (SELECT COUNT(*) FROM clean.repair_log),                                                     1182,    0)
) AS c(check_name, got, expected, tol);

-- Action Center (after sql/ops_schema.sql): the starting point of every problem counter must equal the verified numbers.
SELECT 'ops ' || problem || ' at start' AS check_name, at_start AS got, expected,
       CASE WHEN abs(at_start - expected) <= 0.01 THEN 'OK' ELSE 'XX' END AS result
FROM ops.v_scoreboard
JOIN (VALUES ('P5', 122226.72), ('P8', 46.05), ('P3', 94), ('P2', 142830.00), ('P9', 154)) AS e(problem, expected) USING (problem)
ORDER BY problem;
