# Task 4: Amira Al Sebou (أميرة السبوع): Intake (Phase 0)

**المصدر:** `brief/AMIRA_AL_SEBOU_HVIA_TASK04.pdf` (10 صفحات صور، اتقرت صفحة صفحة في 2026-11-24)
**العنوان:** Advanced Data Engineering, BI & AI Challenge: *From messy data to trusted decisions.*

## 1. العميل باختصار
أميرة السبوع: بيزنس هدايا ومستلزمات مواليد (بوكسات سبوع، بطاطين، دباديب، رضّاعات…)، عندها فرعين ومندوبين مبيعات.
الداتا export من **السيستم الحقيقي اللي بيشتغلوا عليه** (PostgreSQL). العملاء anonymized، وأسعار وتكاليف المنتجات ومبالغ الخزنة **متغيّرة للتدريب**. أما أسماء المنتجات فحقيقية، والفواتير والمندوبين «original» ومحميين.

## 2. المطلوب (من الـ brief)
**الرسالة الأساسية:** «The hard part is making data trustworthy». الـ preprocessing هو قلب التاسك، مش حاجة جانبية.

| # | الجزء | السؤال اللي بيجاوبه | ملاحظات من الـ brief |
|---|---|---|---|
| P | **Data Quality Lab** | نقدر نثق في الداتا؟ | Profile ← Diagnose ← Repair ← Validate ← Document. **Never delete records blindly.** Repair log (إيه اتغيّر، ليه، مين، إمتى) + lineage (source ← transform ← final) |
| 1 | Executive Command Center | البيزنس بيكسب كام فعلًا؟ | Sales / Orders / Collections / Refunds / Branches / Sales Reps |
| 2 | Product Pricing & Profit Lab | فين الأسعار والهوامش الغلط؟ | Price anomalies، margins، cost analysis، what-if scenarios. **Preserve historical invoice facts** |
| 3 | Customer 360 & Retention | مين بيرجع ومين بيمشي وليه؟ | RFM، segmentation، repeat purchase، next best action |
| 4 | Treasury Reconciliation | نقدر نثق في رصيد الخزنة؟ | Receipts / payments / refunds / discrepancies، وreconciliation report |
| 5 | Forecasting & Anomaly Engine | الطلب رايح فين؟ وإيه اللي مش راكب؟ | Time series، validation، anomaly alerts، uncertainty |

**التسليم (Final Mission):** SQL & ETL · Data Quality Report · BI Dashboards · Forecasting · Documentation · **Live Demo**

**مشاكل الجودة اللي الـ brief بيلمّح لها:** Arabic text مش موحّد (أميرة/اميره/Amira)، missing values، duplicates، outliers، cross-table mismatch (orders لعملاء مش موجودين)، categories مش موحّدة، تواريخ وstatus غلط.

## 2b. قواعد المنتور (رسالة الجروب، 2026-11-25)، ودي إلزامية
1. **الـ preprocessing يبقى AI automated جوه الكود.** ممنوع manual: ماينفعش نعدّي بعنينا على الصيغ. مثال المنتور: «عرض ال ٦ قطع» = «عرض ست قطع».
2. **ممنوع نرفع الداتا لـ AI على الإنترنت** (ChatGPT وغيره) عشان أمان الداتا. **موديلات مجانية local بس:** Ollama / Mistral.
3. **ممنوع نطلب من AI «اعملي handling وهاتلي الداتا جاهزة».** الـ AI يبقى model شغال جوه الـ pipeline بتاعنا.
4. نطلّع كل الجداول من ملف الـ SQL بنفسنا، والداتا بيز **PostgreSQL**.

**الجهاز (اتفحص 2026-11-25):** RAM 8GB، مفيش GPU، ومفيش Ollama ولا PostgreSQL متسطّبين. يعني محتاجين موديلات صغيرة، ومانبعتش كل صف للـ LLM، نبعت بس الحالات اللي عليها شك.

## 3. الداتا: أول نظرة (`data/raw/amira_training_original_invoices_fixed.sql`)
- **42 table** (زي ما الـ brief قال)، **منهم 17 فاضيين** (0 صفوف).
- أكبر الجداول: audit_logs 2,297 · notifications 1,716 · manual_product_suggestions 1,241 · invoice_items 1,213 · payments 571 · products 461 · invoices 409 · expenses 363 · customers 335 · customer_addresses 330 · treasury_additions 115.
- الجداول الفاضية فيها: `refunds`، `categories`، `sales_targets`، كل جداول `inventory_*`، وكل جداول `supplier_*`.
- **الفترة: من 2026-10-09 لـ 2026-11-21 (حوالي 6 أسابيع بس).**
- 2 فرع، 6 مندوبين، 9 users. فيه كمان جداول `nexus_*` (جلسات ورسايل assistant جوه السيستم).
- ملاحظة: الـ README بيقول اسم الملف `…_dirty_custom.sql`، لكن الملف الفعلي اسمه `…_fixed.sql`.
- مفيش PostgreSQL متسطّب على الجهاز، بس Docker موجود.

## 4. أول مخاطر شايفها (لازم نتعامل معاها بدري)
1. **الـ Forecasting على 6 أسابيع:** مفيش seasonality ولا سنة نقارن بيها. لو عملنا forecast شهري بـ «97% accuracy» زي الصورة، المنتور هيكسره في ثانية. الصح: baseline يومي/أسبوعي + uncertainty واسع + نقول الـ limitation بصراحة، والقيمة الحقيقية تبقى في الـ **anomaly detection**.
2. **جدول `refunds` فاضي** والـ brief طالب Refunds في App 1 وApp 4. يا إما المرتجعات متسجلة في مكان تاني (invoices ملغية؟ status؟ payments بالسالب؟)، يا إما مش موجودة خالص، ولازم نعرف.
3. **Inventory فاضي:** يعني مفيش stock analysis، ونقول ده صريح بدل ما نخترع.
4. **«Preserve historical invoice facts»:** الأسعار في `invoice_items` هي اللي حصلت فعلًا. التصليح بيبقى في layer جديدة، والـ raw مايتلمسش.
5. **الحجم صغير (409 فاتورة):** كل رقم لازم n واضح جنبه، ومنعملش headline على segment فيه 5 عملاء.

## 5. أسئلة للمنتور (قبل ما نبني)
1. **الديدلاين** إمتى؟ والـ Live Demo هيبقى إمتى وقدام مين؟
2. **التسليم:** نعمل الـ 5 Apps كلهم، ولا الأساس (Quality + App 1) + 2–3 deep dives؟
3. **Refunds:** فيه مكان تاني فيه المرتجعات، ولا نعتبرها مش متسجلة؟
4. **التصليح:** نصلّح جوه PostgreSQL (schema `clean` جنب `raw`)، ولا مسموح tool تانية؟ والـ dashboard ببرنامج معين (Power BI؟) ولا حر؟
5. **الـ Forecasting:** متوقعين إيه بداتا 6 أسابيع؟ forecast فعلي ولا baseline + anomaly كفاية؟

## 6. افتراضات مؤقتة (لحد ما المنتور يرد)
- الديدلاين: **مجهول** (منبنيش أي خطة على تاريخ مش معروف).
- الستاك: PostgreSQL في Docker (raw ← staging ← clean ← mart)، وPython للـ profiling والـ forecasting، وn8n للأتمتة، وdashboard يتحدد بعد رد المنتور.
- الأتمتة المبدئية (Phase 5 هو اللي يحسمها): daily data-quality guard، وتنبيه discrepancy في الخزنة، وتنبيه price anomaly وقت الفاتورة، وتنبيه عملاء at-risk.

## Gate 0
- [x] كل deliverable مكتوب (§2)
- [ ] الديدلاين معروف أو متسأل عنه ← السؤال 1
- [ ] أسئلة المنتور اتبعتت (§5)
