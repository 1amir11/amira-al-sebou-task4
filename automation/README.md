# Automation: 5 n8n workflows (Amira Al Sebou)

The workflows act on the results of the analysis. They read from the **trusted layer** (`clean.*` / `mart.*` + `public.audit_logs`) **read-only** and send to the owner on Telegram. None of them writes to the shop's database or messages a customer on its own.

| # | File | Runs | Reads | Sends | Solves |
|---|---|---|---|---|---|
| 1 | `01_balance_reminder.json` | every day 10:00 + webhook `amira-balance-reminder` | `ops.v_collection_queue` (the dashboard's collection queue) + `clean.customers` | the reminders the owner requested in the Action Center first (⭐), then the stage reminders (day 3 / day 7 / call after 14 days) with WhatsApp links; invoices marked promised / dispute / collected are left out; after a successful send it marks the requested ones as sent in `ops.collection_actions` | P5 balances that don't get collected |
| 2 | `02_maker_checker.json` | webhook `amira-money-change` (before an edit) + every night 23:00 | the request + `public.audit_logs` / `approval_requests` | Approve/Reject to the owner for any delete/cancel or a change ≥ 1,000; a nightly list of whatever went through without approval | P3 money edits without review |
| 3 | `03_owner_digest.json` | every Saturday 10:00 + webhook `amira-owner-digest` | one SQL query for the week | 5 numbers + the top 3 actions in a fixed priority | P2 P5 P8 P10 |
| 4 | `04_anomaly_alerts.json` | every day 21:00 + webhook `amira-anomaly-alerts` | the day + the 42 days before it | 🔴 sales spike · 🟠 abnormal money edits / sale below cost · 🔵 price > 20% below normal, money without an invoice, line without cost | P11 + the data-trust guard (S1) |
| 5 | `05_online_order_to_invoice.json` | webhook `amira-online-order` | the order message + product prices (read-only) | a draft invoice with the **deposit as a payment on the invoice**, a reply to the sender, and a Telegram to whoever enters it | S7: P2 money without an invoice |

## How to set them up (about 15 minutes)
1. **Import:** in n8n, Workflows → Import from File, for each file.
2. **Two credentials** (the files carry no ids or secrets):
   - `Amira trusted DB (read-only)`: Postgres with a user that has SELECT only. The DB admin creates it like this (sets the password himself):
     ```sql
     CREATE ROLE n8n_reader LOGIN;
     GRANT USAGE ON SCHEMA clean, mart TO n8n_reader;
     GRANT SELECT ON ALL TABLES IN SCHEMA clean, mart TO n8n_reader;
     GRANT SELECT ON public.audit_logs, public.approval_requests TO n8n_reader;
     -- decisions layer (sql/ops_schema.sql): read the queues, and mark reminders as sent (workflow 1) and nothing else
     GRANT USAGE ON SCHEMA ops TO n8n_reader;
     GRANT SELECT ON ALL TABLES IN SCHEMA ops TO n8n_reader;
     GRANT UPDATE (executed_at, executed_by) ON ops.collection_actions TO n8n_reader;
     ```
   - `Amira Telegram bot`: a bot of the shop's own from @BotFather (not HVIA's or a personal one).
3. **Config node** in each workflow:
   - `chat_id` = the owner's chat. While it's empty the workflow **only logs** and sends nothing.
   - Clear the demo dates (`as_of`, `window_end`, `week_end`, `day`) so the workflow runs on today's date.
4. Activate them one at a time, starting with 3 (digest), then 1, 4, 2 and 5.

## What was tested (and what wasn't)
| Workflow | Test | Result | Tag |
|---|---|---|---|
| 1 | logic on the real data locally + a cloud run with sample data · 29 Nov: the Action Center version, cloud run with 4 synthetic invoices (2 requested) + the mark-as-sent UPDATE on PostgreSQL 16 in a rolled-back transaction | 36 invoices · 93,450.72 EGP (call 17 · day7 13 · day3 6), the same number as the dashboard · requested reminders listed first, marked sent only after a successful send | computed |
| 2 | auto-approve and pending paths + nightly scan | 178 money edits, 94 of them should have gone to the owner | computed |
| 3 | week of 15 → 21 Nov | 141,529 vs 171,209.72 (▼17%), matches `mart.daily` | computed |
| 4 | replay of 44 days (9 Oct → 21 Nov), recomputed a second way from `mart/daily.csv` | 9 Nov: 82,475 = 3.4× (normal up to 67,290). Spikes: 26 Oct, 28 Oct, 9 Nov · edits: 24 Oct (13), 30 Oct (23), 12 Nov (18). Telegram fires ~13 of 44 days | computed |
| 2 | 30 Nov: Approve / Reject path, live in the cloud, no bot | a 5,000 change and a delete both waited for the owner; opening `approve_url` finished with `approve`, `reject_url` with `reject`. **Fixed:** the links were built as `resumeUrl?decision=`, but `resumeUrl` already carries `?signature=`, so they returned 401; now `&decision=`. The reply also returns both links, so approval works without any chat | computed (test request) |
| 5 | two synthetic orders (no real customer) | deposit on the invoice, usual price filled in when missing, unknown product + price below normal + deposit > total all caught | computed (synthetic data) |

**Not tested yet:**
- The trusted layer was built and checked on a local PostgreSQL 16 (29 Nov, `sql/check_pg.sql` 10/10 OK), but the workflows themselves haven't been pointed at a live database yet (the cloud tests pin the DB node with sample data). The first run on the client's server is the real test.

## Decisions to know
- **Workflow 4 is out-of-sample:** each day is compared with the days *before* it only, so it can catch a spike while it's happening. That's why its list isn't identical to the dashboard, which looks at the whole period at once.
- **Workflow 4 doesn't send for 🔵 alone:** the blue lines show up almost daily, and sending daily would make the owner ignore the message.
- **Workflow 5 doesn't write to the shop system:** the "Create invoice" node is disabled until the client gives an API and agrees. The message parser is rules, not AI, so customer messages don't go to an outside service without approval.

## Questions for the client before going live
1. Is there an API for the shop system to create an invoice and a payment? (needed to switch on step 5's node)
2. Are the phones masked on purpose in the export? On the current data, 0 out of 335 customers have a real number, so the WhatsApp links and customer matching by phone won't work until the real phones come in.
3. Is the 1,000 EGP approval threshold right for the owner?
4. Who receives the Telegram: the owner only, or the online rep too?
