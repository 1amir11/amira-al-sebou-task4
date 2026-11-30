# HVIA Task 4: Amira Al Sebou (data quality + 5 BI/AI apps + automation)

Data: one shop system export (pg_dump), **9 Oct → 21 Nov 2026 (44 days)**. Every number has a tag: `computed` (calculated) / `scenario` (assumption) / `hypothesis` (waiting for the client to confirm).

## If you only have two minutes
1. **The shop's own numbers can't be trusted as they are.** The treasury table says 3,214,982 EGP of additions; rebuilt from the audit log, the real figure is **246,897.50**. So we built a trusted layer (raw → staging → clean → mart) that repairs 1,090 values and flags 92, each with a recorded rule, and deletes no rows. `computed`
2. **142,830 EGP came in with no invoice** = 13.7% on top of invoiced sales (1,045,974). Most of it is the balance of online orders. `computed`
3. **Customers owe 122,226.72** across 49 invoices; **54,925** of it is older than two weeks. `computed`
4. **Nobody knows the profit.** Cost is known for only 46.1% of revenue, and for bags (52% of sales) only 25%. The margin on the known part is 35.4%. `computed`
5. **178 money edits/deletes, 89% by one user, and 0 approvals.** `computed`
6. **What we built:** an offline dashboard telling this story (5 apps) + 5 n8n workflows that act on it (reminders, maker-checker, weekly digest, anomaly alerts, and an online order that becomes an invoice from the first minute).
7. **One dashboard for the analysis and the action (`delivery/dashboard.html`, served with its work queues by `app/server.py` + PostgreSQL):** every page is one of the brief's apps, in the same story style. Opened through the local server, each page also shows its problem's work queue live from the database, so the problem gets seen and closed in the same place. Each problem is a work queue (collection, missing costs, unreviewed money edits, money with no invoice, product names); the owner takes a decision per row, it is written to the `ops` schema, and the problem's counter goes down. n8n carries out the decisions that need an action outside the app (workflow 1 sends the requested reminders and marks them sent).

## The deliverables (from the brief)
| Required | Where |
|---|---|
| SQL & ETL | `sql/trusted_layer.sql` (PostgreSQL) + `scripts/10–52` (the same rules in Python) |
| Data Quality Report | `delivery/DATA_QUALITY_REPORT.md` |
| BI Dashboards (5 apps) | `delivery/dashboard.html`: the 5 apps + Data Quality + a decision log. Double-clicked it is the read-only offline analysis; opened through `python app/server.py` each page also gets its live work queue |
| Forecasting | in the dashboard (App 5): next 7 days + the boy/girl colour mix |
| Automation | `automation/` (5 n8n JSON + README) |
| Problem-solving part | the work queues inside the same dashboard (`dashboard/src/work.jsx`) + `app/server.py` (local API) + `sql/ops_schema.sql` (decisions layer): counters that go down |
| Documentation | this file + `docs/` (one file per phase) |
| Live Demo | `delivery/DEMO_SCRIPT.md` |

## How to run it from scratch
Requirements: Python 3.11+ with `pandas` and `numpy`, and Node 20+ (for building the dashboard only). The raw dump goes in `data/raw/` (it's not in git because it holds client data and password hashes).

From the `TASK 4/` folder:
```
python scripts/10_parse_dump.py           # reads the dump (READ-ONLY) → data/extracted/*.csv
python scripts/11_profile_checks.py       # 57 understanding checks → outputs/11_quality_checks.csv
python scripts/30_discovery_treasury.py   # Phase 3: treasury
python scripts/33_discovery_sales.py      # Phase 3: sales, profit, aging, demand
python scripts/34_expense_taxonomy.py     # Phase 3: expenses + supplier balances
python scripts/40_verify_sql.py           # second path (SQL) for the headline numbers → 18/18
python scripts/50_product_names.py        # product name cleaning (rules + a local model, offline)
python scripts/51_build_trusted_layer.py  # trusted layer → data/trusted/amira_trusted.sqlite + outputs/mart/
python scripts/52_verify_trusted.py       # verify the trusted layer → 22/22
python scripts/60_build_dashboard.py      # dashboard numbers → dashboard/src/data.json
python scripts/61_verify_dashboard.py     # second path for the dashboard numbers (incl. RFM) → 24/24
cd dashboard && npm run build             # → delivery/dashboard.html (one offline file)
```
It runs in about 20 seconds. **Tested on 26 Nov:** the whole pipeline reran from the dump and came out identical to the previous output (data.json and dashboard.html byte for byte; the repair log differs only in the run timestamp).

On PostgreSQL, from the `TASK 4/` folder:
```
createdb amira
psql -d amira -v ON_ERROR_STOP=1 -f data/raw/amira_training_original_invoices_fixed.sql
psql -d amira -v ON_ERROR_STOP=1 -f sql/trusted_layer.sql
psql -d amira -f sql/check_pg.sql          # every row must say OK
```
✅ **Tested on 29 Nov on PostgreSQL 16:** the dump restored into an empty database, `trusted_layer.sql` ran with no errors, and `check_pg.sql` gave **10/10 OK** (net sales, live invoices, off-invoice money, true treasury, open balance and invoices, cost coverage, bag revenue, product map rows, repair log rows). The repair log counts per rule match the Data Quality Report exactly. The n8n workflows have not been pointed at a live database yet (they were tested with pinned data).

### The dashboard with its work queues (analysis + action)
One dashboard, the same pages and style as the offline file. The top bar shows only the pages the signed-in role may open, each with the number of items still open in its queue, and the role, the decision log and sign-out at the end. A **To do | Analysis** switch shows one of the two at a time; in the analysis the first 3 sections are open and the rest sit behind "Show more details". Pages: Home = Executive (App 1) · Pricing & profit (App 2 + P8) · Customers (App 3 + P5) · Treasury (App 4 + P2/P3) · Forecast (App 5 + P11 bag purchase plan, `scenario`) · Data quality (+ P9). The decision log opens from the top bar.
```
psql -d amira -v ON_ERROR_STOP=1 -f sql/ops_schema.sql   # decisions layer (schema ops); re-running keeps recorded decisions
pip install psycopg2-binary                               # once
python app/server.py set-pin owner                        # once per role: owner, admin, online_rep (asks twice, nothing echoed)
python app/server.py                                      # http://127.0.0.1:8765 · connection = PGHOST / PGUSER / PGPASSWORD / PGDATABASE (default amira)
```
`app/server.py` is Python's standard library + psycopg2, bound to 127.0.0.1. It serves `delivery/dashboard.html` and two endpoints: `GET /api/state` (the queues, the counters and the decision log from the `ops` views) and `POST /api/decide` (one decision = one INSERT into `ops`, from a fixed list of decision types, every value a parameter). Opened by double-click instead, the same file is the read-only analysis and says how to start the server.

**Roles (who sees and does what).** You sign in with your role's PIN. The role decides the pages, the views and the buttons; the server sends that role only the data it may see, and refuses any decision outside it (`not_allowed`), even if it is sent from outside the page. Who decided is taken from the session, never from the request. The matrix is one dict, `ROLES` in `app/server.py`; the page reads it from `/api/state`. It is a proposal to confirm with the owner (`hypothesis`):

| Role | Sees | Can decide |
|---|---|---|
| Owner | every page, To do + Analysis | everything; the only one who reviews money edits and marks money "not a sale" |
| Admin | To do on every page; Analysis only on Pricing, Customers, Forecast, Data quality (not the Executive P&L or Treasury) | collection, costs, names, link / needs invoice. Not the money-edit review: most of those edits are the admin's own (P3) |
| Online rep | Customers, To do only | remind, promised, dispute. Not "collected": cash is closed by the admin or the owner |

**Sign-in (PIN per role).** PINs are 4–8 digits, stored only as a salted PBKDF2 hash in `app_auth.role_pins` (its own schema, outside what the n8n reader can see); no PIN is in any file or in git. A sign-in gives a random session token kept in the server's memory for 12 hours (a restart signs everyone out); 5 wrong PINs lock that role for a minute. Limits: it is a shared PIN per role, not a personal account, and the server is plain HTTP on 127.0.0.1 only (fine on the shop's own PC, not for a network without HTTPS). The analysis numbers are built into the HTML file itself, so the double-clicked offline file goes to the owner only. **Tested (29 Nov):** no session → 401; wrong PIN refused; 5 wrong PINs locked the role even for the right PIN; each role received only its own data (the online rep got the collection queue and one counter, not the money edits); an online rep's token sending `actor: owner` was refused for "collected" and its reminder was saved under `online_rep`; after sign-out the token stopped working. The test PINs were then deleted.

The Executive page starts with **the five problems, from the start to now** and **today's work**: the 3 oldest balances (collected / promised + date / remind), the 3 biggest products with no cost (a cost box), and the 3 biggest unapproved deletes (approve / reject / ask why). Each problem's page has its full queue right under its headline. One click records the decision, a message says what moved, and the counters move.

| Page | Problem | The queue | The decision | The counter that goes down |
|---|---|---|---|---|
| Collection | P5 | 49 open invoices, oldest and biggest first | remind / promised (date) / collected / dispute | balance still to collect (starts 122,226.72) |
| Cost | P8 | products sold with no cost, biggest revenue first (45 names = half the missing revenue) | the unit cost, once per product | revenue with a known cost (starts 46.05%, target 90%) + live margin |
| Money edits | P3 | 94 deletes / cancels / changes ≥ 1,000 with no approval | approve / reject / ask | edits not reviewed |
| Money with no invoice | P2 | 87 treasury lines (142,830); an open invoice with the same amount is shown only as a place to start looking (amount alone was tested in Phase 3 and is below chance), and the invoice number is typed by hand | balance of an existing invoice / order that needs an invoice / not a sale | unexplained EGP |
| Product names | P9 | 154 names the model wasn't sure about | same product / different | names waiting (a "same" also moves the line's cost) |

Every decision is a new row (append-only, with who and when); the latest row per item counts, and the decision log page shows the history. The dashboard writes only to `ops.*`; the shop system (`public.*`) and the trusted layer are read-only. **Tested on PostgreSQL 16 (29 Nov):** every queue query, every counter's starting value (`check_pg.sql`, 15/15 OK), and the decision → counter → n8n "sent" loop (inside a rolled-back transaction). The dashboard was then clicked through in a browser (29 Nov), one decision of each type: "collected" took the balance from 122,227 to 112,227, a cost took coverage from 46.1% to 49.1% (and a second one to 50.9%), "reject" took the unreviewed edits from 94 to 93, "needs invoice" took the unexplained money from 142,830 to 125,230, "same product" took the names from 154 to 153, a link to a non-existent invoice was refused by the server (the message is shown in the dashboard's language), and the decision log listed all of them. The test decisions were then cleared, and `check_pg.sql` (15/15) and `61_verify_dashboard.py` (24/24) still pass.

## File map
```
brief/        the brief and the data description (from HVIA)
data/         raw (dump) · extracted (CSV) · trusted (sqlite)      ← not in git
docs/         00_INTAKE → 01_BUSINESS → 02_DATA → 03_PROBLEMS → 05_SOLUTIONS  (one file per phase)
scripts/      10–61 in the order above
sql/          trusted_layer.sql (PostgreSQL, the same rules R01..R10) · ops_schema.sql (decisions layer) · check_pg.sql
app/          server.py (serves the dashboard + its work-queue API on 127.0.0.1)
outputs/      every check and analysis table · outputs/mart/ = the tables the dashboard reads
dashboard/    React + Recharts: the analysis displays data.json and computes nothing; work.jsx = the live work queues
delivery/     dashboard.html · DATA_QUALITY_REPORT.md · DEMO_SCRIPT.md
automation/   5 n8n workflows + their README
```

## Rules we followed
- The raw data was not modified. The repairs are columns next to the original value, and every value is in `clean.repair_log` with its rule and evidence.
- Every important number was computed twice in different code (pandas vs SQL, or SQL vs pure Python), and they match.
- No client data went to an AI service on the internet. Product name cleaning is a local model in the code (TF-IDF + cosine, numpy).
- Questions still open for the client are in `delivery/DEMO_SCRIPT.md` and `automation/README.md`.
