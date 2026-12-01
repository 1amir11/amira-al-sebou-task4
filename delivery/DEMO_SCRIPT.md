# Live Demo script: Amira Al Sebou (~10 minutes)

The rule: **a story, not a tour of the buttons.** Every part = problem → evidence (number) → what we built → what it means for the owner.
Have open before you start: `python app/server.py` → http://127.0.0.1:8765 (the dashboard with its work queues) + n8n on the "HVIA Task 4 · Amira Al Sebou" folder + an empty browser tab (for the approve link).

## 0. The opening (30 seconds)
> "Six weeks of data from the shop. Before any analysis, we asked: can we trust these numbers in the first place? The answer was no. So the first thing we built is a layer of numbers you can trust, and everything after it stands on that."

## 1. Data you can trust (1.5 minutes): the dashboard's Data quality page
- The treasury table says **3,214,982**; rebuilt from the audit log it's **246,897.50**. That's how big the gap is.
- 1,090 values repaired and 92 flagged, each with its rule and evidence in the repair log. **0 rows deleted.**
- Product names: 779 → 732 distinct names, with a local model in the code, and no data leaves the machine.
- **For the owner:** any number you see from here on can be traced back to its source.

## 2. Money outside the system (2 minutes): the Executive + Treasury pages
- **142,830 EGP** came in with no invoice (13.7% on top of sales). Most of it is the balance of online orders.
- **178** money edits/deletes, 89% by one user, and **0** approvals.
- **For the owner:** part of the income never appears in the sales figures, and anyone can change an amount with no review.

## 3. Collection and profit (2 minutes): the Customers + Pricing pages
- Customers owe **122,226.72**; **54,925** of it is past two weeks.
- Cost is known for **46%** of revenue only, and for bags (52% of sales) only **25%**. The margin on the known part is 35%, and you can't generalise it to the rest.
- RFM: 99% of customers bought for one occasion only, so we don't pretend there's "loyalty". The segmentation is by recency × value × who still owes, with a next best action for each segment (20 large recent customers = ask them for a referral).
- **For the owner:** you're pricing without knowing the profit, and there's cash sitting with customers.

## 3b. Closing the problems from the same dashboard (2 minutes), the core of the demo
Sections 1–3 are already on screen in this dashboard: on every page the headline and its evidence come first, then the problem's work queue. (Double-clicking `dashboard.html` gives the same pages read-only, for anyone without the database.)
1. Executive page: "The strip is the five problems from the start to now: 122,227 still to collect, 142,830 unexplained, 46% of revenue with a known cost, 94 unreviewed money edits, 154 names. Under it is today's work, not more numbers."
2. **Collection:** on the first invoice (10,000) press "Collected" → the strip shows 112,227 (−10,000). On another press "Remind" → it's what workflow 1 sends tonight and marks as sent.
3. **Cost:** Pricing page, type the cost of the top bag → Save → the message says coverage went from 46.1% to 49.1% and gives the new margin. "45 entries cover half of the missing revenue."
4. **Money edits:** Treasury page, "Reject" on a delete → 93 (−1). Then the Decisions page shows who decided and when.
- **For the owner:** "this isn't a report you read once. It's a list you work through, and you watch the number go down."
- **After the demo, clear the test decisions** (or rerun on a fresh copy): `TRUNCATE ops.collection_actions, ops.product_costs, ops.edit_reviews, ops.offinvoice_resolutions, ops.name_reviews;`

## 4. The automation acting on all this (3 minutes): n8n, the strongest part of the demo
Show each workflow's canvas and what it produces. n8n runs in the cloud and can't reach the local database, so the numbers below come from running the same SQL and logic on the trusted layer locally (`automation/README.md`, "What was tested"). Workflow 2 runs live, because its approval path needs no database:
1. **Weekly digest (3):** every Saturday the owner gets 5 numbers + 3 actions. Week of 15–21 Nov: 141,529 ▼17%.
2. **Balance reminder (1):** 36 invoices = 93,450.72 sorted into day 3 / day 7 / call. It reads the dashboard's collection queue (`ops`): the reminders requested there go first (⭐) and get marked sent, and promised / disputed / collected invoices are left out.
3. **Maker-checker (2), live:** "Test workflow" on the webhook with a change of 5,000 → the reply is `pending_owner` with `approve_url` and `reject_url` → **open `approve_url` in the browser in front of them** → the execution finishes with `decision: approve`. In production the same two links reach the owner on the channel they choose. A change under 1,000 is approved at once; a delete always waits for the owner.
4. **Anomaly alerts (4):** on 9 Nov: sales 82,475 = 3.4× a normal day → 🔴 alert.
5. **Online order → invoice (S7):** send an order message → a draft invoice comes back with the deposit **on the invoice**, not as a treasury line. "The client didn't ask for this; we noticed it because it's the source of the 142,830."

## 5. The close + the ask (1 minute)
> "What we need from you: 20 minutes to check 5 things: are the phones masked on purpose? Is there an API for the system? Is 1,000 EGP the right approval threshold? Where should the alerts go, and to whom? And is the customer named "عميل تجريبي" test invoices or real sales?"

---

## Questions they might ask (and the honest answer)
| Question | Answer |
|---|---|
| Why do the early docs say bags are 61%? | That was a first rough grouping. After cleaning the names, "عرض ال 30 شنطه" became a package, so bags = 52%. Both numbers are documented with the reason. |
| The dashboard says 4 spike days but the alert says 3? | The dashboard looks at the whole period at once. The workflow compares each day only with the days before it (as it would run live), so 14 Oct didn't have enough history. |
| 30 Oct: 23 edits in one place and 20 in another? | The anomaly counts every edit that day; the maker-checker counts only edits that changed money and had no approval. The definitions differ, so it's not a contradiction. |
| The boy share swings between how much and how much? | 24%–75% with 7-day blocks, and 37%–66% with calendar weeks. The number depends on how you cut the week, but the swing is large either way. |
| The purchase plan says the boy share swung 31%–76%, the chart says 24%–75%? | The plan counts bag pieces whose name carries a colour; the chart counts money on all items. Different measures, same message: the mix is not 50/50 and not stable, so keep 20–30% unprinted. |
| Where's the classic RFM (scores 1–5)? | 323 of 326 customers bought once, so F is identical for everyone and the scores would be fake differentiation. We showed that openly and segmented on R × M + who still owes. |
| Did you run it on PostgreSQL? | Yes, on PostgreSQL 16: the dump restored into an empty database, the trusted layer ran with no errors, and 10 headline numbers matched the Python/SQLite results (10/10). The next run is on their own server. |
| Why isn't the order parsing AI? | So customer messages don't go to an outside service without your approval. It's ready to become AI once you agree. |
| Who is "عميل تجريبي" in the collection list? | A customer in your own data literally named "test customer": 11 live invoices = 22,870 EGP (2.2% of sales), 7,425 of it still open. We didn't remove it, because that would be a guess about your business; it's question 5 for you. |
| Does the system write to our database? | No. Everything is read-only, and creating the invoice stays switched off until you give an API. |

## Before the rehearsal (checklist)
- [ ] No bot for the demo: `chat_id` stays empty in every Config, so the workflows log their message and send nothing. The channel is chosen with the client (question 4).
- [ ] Approve / Reject in the maker-checker: tested 30 Nov without a bot (request → `approve_url` → `decision: approve`, and the same for reject).
- [ ] Open `dashboard.html` by double-click with the internet off: it must show the analysis read-only.
- [ ] Set the three PINs once: `python app/server.py set-pin owner`, then `admin`, then `online_rep` (nothing is echoed).
- [ ] `python app/server.py`, open http://127.0.0.1:8765, sign in as the owner and click through today's work once; then sign in as the online rep to show they see only the collection queue. Clear the decisions after the rehearsal.
- [ ] The video: the same order as above, 5–7 minutes, starting with the problem and not the buttons.

## A message to the client after the demo
> Hello, thank you for the data. In six weeks we found 142,830 EGP collected with no invoice, 122,226 still owed by customers, and cost known for only 46% of sales. We prepared a dashboard and a set of automations that address this.
> Could we have 20 minutes this week to confirm 5 points before we finalise things? (1) Are the phone numbers in the export masked on purpose? (2) Is there an API for the system to create an invoice and a payment? (3) Is 1,000 EGP the right threshold for the owner's approval of an edit? (4) Where should the alerts go (Telegram, WhatsApp or email), and to whom? (5) The customer named "عميل تجريبي" (test customer) has 11 live invoices = 22,870 EGP: are these test invoices or real sales?
