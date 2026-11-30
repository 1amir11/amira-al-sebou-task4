import { useEffect, useMemo, useState } from "react";
import { Area, Bar, BarChart, CartesianGrid, Cell, ComposedChart, LabelList, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import D from "./data.json";
import { AR } from "./i18n.js";
import LOGO from "./logo.webp"; // shop logo (sent by Amir), cropped to 240px; inlined into the single HTML file
import { Alerts, Bars, BarsV, C, ChartTip, Ctx, Empty, Legend, Section, Table, Tag, Weekly, compact, egp, fmt, pct, useApp } from "./ui.jsx";
import { CollectionWork, CostWork, DecisionLog, NameWork, Main, OpsProvider, OpsStatus, RoleNav, Account, Progress, PurchasePlan, Toast, TodayWork, TreasuryWork } from "./work.jsx";

// Story-report layout (direction C, picked by Amir 2026-11-26): each section = a sentence with the number in it,
// a short line under it, then one visual. Numbers come from data.json (60_build_dashboard.py, checked by 61_verify).

// ---------- fact tables behind the filters ----------
const FX = D.facts;
const rowsOf = (cols, rows) => rows.map((r) => Object.fromEntries(cols.map((c, i) => [c, r[i]])));
const INV = rowsOf(FX.inv_cols, FX.inv);
const ITEMS = rowsOf(FX.item_cols, FX.items);
const OFF = FX.off.map(([day, amount]) => ({ day, amount }));
const INV_BY_NO = Object.fromEntries(INV.map((r) => [r.number, r]));
const DAY = 864e5;
const addDays = (s, n) => new Date(Date.parse(s + "T00:00:00Z") + n * DAY).toISOString().slice(0, 10);
const dayIdx = (s) => Math.round((Date.parse(s + "T00:00:00Z") - Date.parse(FX.start + "T00:00:00Z")) / DAY);
const ALL_DAYS = Array.from({ length: dayIdx(FX.end) + 1 }, (_, i) => addDays(FX.start, i));
const sum = (a, f) => a.reduce((s, r) => s + f(r), 0);
const groupSum = (rows, key, fields) => {
  const m = new Map();
  for (const r of rows) {
    const k = r[key];
    if (!m.has(k)) m.set(k, Object.fromEntries([[key, k], ...fields.map((f) => [f, 0]), ["n", 0]]));
    const g = m.get(k);
    fields.forEach((f) => { g[f] += r[f] || 0; });
    g.n += 1;
  }
  return [...m.values()];
};
const famOrder = (a, b) => FX.families.indexOf(a.family) - FX.families.indexOf(b.family);
const AGE = [["0-7 days", 7], ["8-14 days", 14], ["15-30 days", 30], ["30+ days", Infinity]];
const STAGES = ["Call now (> 14 days)", "Day-7 reminder", "Day-3 reminder", "Not due yet (< 3 days)"];
const stageOf = (age) => (age < 3 ? STAGES[3] : age < 7 ? STAGES[2] : age <= 14 ? STAGES[1] : STAGES[0]);
const FULLDAY = { Sat: "Saturday", Sun: "Sunday", Mon: "Monday", Tue: "Tuesday", Wed: "Wednesday", Thu: "Thursday", Fri: "Friday" };
const MON = { en: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], ar: ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"] };
const dayLabel = (s, lang) => { const d = new Date(s + "T00:00:00Z"); return `${d.getUTCDate()} ${MON[lang][d.getUTCMonth()]}`; };

// highlighted numbers inside sentences
const B = ({ children }) => <span className="b">{children}</span>;
const R = ({ children }) => <span className="r">{children}</span>;
const O = ({ children }) => <span className="o">{children}</span>;

function Hero({ kick, children, lede, tag }) {
  return (
    <header>
      <div className="kick">{kick}</div>
      <h1 className="hero">{children}</h1>
      {lede && <p className="lede">{lede} {tag && <Tag t={tag} />}</p>}
    </header>
  );
}

// ---------- 1. Executive ----------
function Executive() {
  const { t, lang, fx, F, setF, mon, say, period } = useApp();
  const E = D.executive;
  const [fam, setFam] = useState(null);
  const inv = fx.inv;
  const sales = sum(inv, (r) => r.total);
  const off = F.rep === "All" ? sum(fx.off, (r) => r.amount) : null;
  const open = inv.filter((r) => r.open > 0.005);
  const openSum = sum(open, (r) => r.open);
  const old = open.filter((r) => r.age > 14);
  const over14 = sum(old, (r) => r.open);
  const aging = AGE.map(([b, hi], i) => {
    const lo = i ? AGE[i - 1][1] : -1;
    const rs = open.filter((r) => r.age > lo && r.age <= hi);
    return { bucket: b, n: rs.length, egp: sum(rs, (r) => r.open) };
  });
  const days = ALL_DAYS.filter((d) => d >= F.from && d <= F.to);
  const byDay = Object.fromEntries(days.map((d) => [d, { invoiced: 0, off: 0 }]));
  inv.forEach((r) => { if (byDay[r.day]) byDay[r.day].invoiced += r.total; });
  fx.off.forEach((r) => { if (byDay[r.day]) byDay[r.day].off += r.amount; });
  const wk = new Map();
  days.forEach((d) => {
    const b = Math.floor(dayIdx(d) / 7);
    if (!wk.has(b)) wk.set(b, { label: mon(FX.week_labels[b]), invoiced: 0, off: 0, partial: FX.week_labels[b].endsWith("*") });
    wk.get(b).invoiced += byDay[d].invoiced; wk.get(b).off += off == null ? 0 : byDay[d].off;
  });
  const weekly = [...wk.values()];
  const fullWeeks = weekly.filter((w) => !w.partial);
  const wMin = Math.min(...(fullWeeks.length ? fullWeeks : weekly).map((w) => w.invoiced));
  const wMax = Math.max(...(fullWeeks.length ? fullWeeks : weekly).map((w) => w.invoiced));
  const reps = groupSum(inv, "rep", ["total", "open"]).sort((a, b) => b.total - a.total).map((r) => ({ ...r, share: r.total / (sales || 1), open_pct: r.open / (r.total || 1) }));
  const itemRev = sum(fx.items, (r) => r.rev);
  const fams = groupSum(fx.items, "family", ["rev", "known", "cost", "lines"]).sort(famOrder)
    .map((r) => ({ ...r, share: r.rev / (itemRev || 1), coverage: r.known / (r.rev || 1), gm: r.known ? (r.known - r.cost) / r.known : null }));
  const bag = fams.find((f) => f.family === "bag") || [...fams].sort((a, b) => b.rev - a.rev)[0];
  const picked = fams.find((f) => f.family === fam) || null;
  const products = picked ? groupSum(fx.items.filter((r) => r.family === fam), "product", ["rev", "known", "cost", "lines"])
    .sort((a, b) => b.rev - a.rev).slice(0, 15).map((r) => ({ ...r, coverage: r.known / (r.rev || 1), gm: r.known ? (r.known - r.cost) / r.known : null })) : [];
  const topOpen = [...open].sort((a, b) => b.age - a.age || b.open - a.open).slice(0, 10);
  const top = reps[0];
  if (!inv.length) return <><Hero kick={period}>{t("No data for this filter.")}</Hero></>;
  return (
    <>
      <Hero kick={`${period} · ${t(F.rep === "All" ? "All reps" : F.rep)}`} tag={F.rep === "All" ? "computed" : null}
        lede={say("What the shop really sold, the money that never reached an invoice, and who still owes.", "المحل باع كام فعلًا، والفلوس اللي مادخلتش فاتورة، ومين لسه عليه فلوس.")}>
        {off != null
          ? say(<>The shop invoiced <B>{egp(sales)} EGP</B>, and took another <R>{egp(off)} EGP</R> that never reached an invoice.</>,
                <>المحل عمل فواتير بـ <B>{egp(sales)} جنيه</B>، وحصّل كمان <R>{egp(off)} جنيه</R> عمرهم ما دخلوا فاتورة.</>)
          : say(<>{F.rep} invoiced <B>{egp(sales)} EGP</B> across {inv.length} invoices.</>,
                <>مبيعات {t(F.rep)} بفاتورة: <B>{egp(sales)} جنيه</B> على {inv.length} فاتورة.</>)}
      </Hero>
      <Progress />
      <TodayWork />

      <Section title={say(<>Sales swing a lot from week to week: from <B>{compact(wMin)}</B> to <B>{compact(wMax)}</B>.</>, <>المبيعات بتتقلب جامد من أسبوع للتاني: من <B>{compact(wMin)}</B> لـ <B>{compact(wMax)}</B>.</>)}
        sub={off == null ? say("Money with no invoice is not linked to a rep, so it is hidden while a rep is selected.", "الفلوس اللي من غير فاتورة مش مربوطة بمندوب، فبتختفي لما تختار مندوب.")
          : say("Blue is invoiced sales, rose is money taken with no invoice. * = week not finished.", "الأزرق = مبيعات بفاتورة، والروز = فلوس اتاخدت من غير فاتورة. * = أسبوع لسه ماخلصش.")}>
        <Weekly data={weekly} a={{ key: "invoiced", name: "Invoiced sales" }} b={{ key: off == null ? null : "off", name: "Collected with no invoice" }} height={280} labels />
        <Table collapsed="Show as table" file="sales_per_week" rows={weekly} cols={[{ k: "Block", id: "label" }, { k: "Invoiced", id: "invoiced", num: 1, f: egp }, { k: "No invoice", id: "off", num: 1, f: egp }]} />
      </Section>

      <Section tag="computed" title={say(<>Customers still owe <B>{egp(openSum)} EGP</B>, and <O>{egp(over14)}</O> of it is older than two weeks.</>, <>العملاء لسه عليهم <B>{egp(openSum)} جنيه</B>، منهم <O>{egp(over14)}</O> عدّى عليهم أكتر من أسبوعين.</>)}
        sub={say(`Made-to-order gifts are normally paid within about 4 days. ${old.length} invoices need a call.`, `الهدايا بالطلب بتتدفع عادةً في حوالي 4 أيام. ${old.length} فاتورة محتاجين مكالمة.`)}>
        <Bars rows={aging} label={(r) => t(r.bucket)} value={(r) => r.egp} lw={100} color={(r, i) => (i < 2 ? C.seq[i + 1] : "var(--serious)")} extra={(r) => `${r.n} ${t("inv.")}`} />
        <details><summary>{say("Show the oldest open invoices", "اعرض أقدم الفواتير المفتوحة")}</summary>
          <Table file="oldest_open_invoices" rows={topOpen} cols={[{ k: "Invoice", id: "number" }, { k: "Rep", id: "rep", tr: 1 }, { k: "Days", id: "age", num: 1 }, { k: "Total", id: "total", num: 1, f: egp }, { k: "Still owed", id: "open", num: 1, f: egp }]} />
        </details>
      </Section>

      <Section title={say(<>{top.rep === "Shop account" ? "The shop account" : top.rep} brings <B>{pct(top.share)}</B> of invoiced sales.</>, <>{t(top.rep)} = <B>{pct(top.share)}</B> من المبيعات بفاتورة.</>)}
        sub={say("Click a name to see the whole dashboard for that rep. Grey text = share still unpaid.", "دوس على اسم عشان تشوف الداشبورد كله للمندوب ده. الرقم الرمادي = اللي لسه مادفعش.")}>
        <Bars rows={reps} label={(r) => t(r.rep)} value={(r) => r.total} lw={110} text={(r) => pct(r.share)} extra={(r) => `${pct(r.open_pct)} ${t("open")}`}
          onPick={(r) => setF((f) => ({ ...f, rep: f.rep === r.rep ? "All" : r.rep }))} picked={reps.find((r) => r.rep === F.rep)}
          title={(r) => `${t(r.rep)}: ${egp(r.total)} · ${r.n} ${t("invoices")} · ${egp(r.open)} ${t("open")}`} />
      </Section>

      {bag && (
        <Section title={say(<>{bag.family === "bag" ? "Bags are" : `${bag.family} is`} <B>{pct(bag.share)}</B> of item revenue, but cost is recorded for only <R>{pct(bag.coverage)}</R> of it.</>,
          <>{t(bag.family)} = <B>{pct(bag.share)}</B> من إيراد الأصناف، والتكلفة متسجلة لـ <R>{pct(bag.coverage)}</R> بس منه.</>)}
          sub={say("Share of item revenue per family, and how much of it has a recorded cost. Click a family to see its products.", "نصيب كل عيلة من الإيراد، وقد إيه منه ليه تكلفة متسجلة. دوس على العيلة تشوف منتجاتها.")}>
          <Bars rows={fams} label={(r) => t(r.family)} value={(r) => r.rev} lw={90} text={(r) => pct(r.share)} extra={(r) => `${t("cost")} ${pct(r.coverage)}`}
            onPick={(r) => setFam(fam === r.family ? null : r.family)} picked={picked} title={(r) => `${t(r.family)}: ${egp(r.rev)} · ${t("Margin")} ${pct(r.gm)}`} />
          {picked && (
            <div className="drill">
              <div className="sec-head" style={{ marginTop: 18 }}>
                <h3>{lang === "ar" ? `${t("Products in")} ${t(fam)}` : `Products in ${fam}`} · {egp(picked.rev)} {t("EGP")}</h3>
                <button className="seg" onClick={() => setFam(null)}>{t("Close")} ✕</button>
              </div>
              <Table file={`products_${fam}`} rows={products} cols={[{ k: "Product", id: "product", ar: 1 }, { k: "Lines", id: "lines", num: 1 }, { k: "Revenue", id: "rev", num: 1, f: egp }, { k: "Cost known", id: "coverage", num: 1, f: pct }, { k: "Margin", id: "gm", num: 1, f: pct }]} />
            </div>
          )}
        </Section>
      )}

      <Section fixed title={say("What to do this week", "المطلوب الأسبوع ده")} sub={say("Ordered by money at stake.", "مترتبين بالفلوس اللي على المحك.")}>
        <Alerts items={E.alerts} />
      </Section>

      <Section fixed tag="scenario" title={say(<>Cash in minus cash out left <B>{egp(E.pnl_result)} EGP</B> for the period.</>, <>الداخل ناقص الخارج ساب <B>{egp(E.pnl_result)} جنيه</B> للفترة.</>)}
        sub={say("Cash basis over 44 days. Stock and open supplier debts are not counted.", "على أساس الكاش في 44 يوم. المخزون وديون الموردين مش محسوبين.")}>
        <details><summary>{say("Show the cash lines", "اعرض بنود الكاش")}</summary>
          <Table plain rows={[...E.pnl, { line: "Operating cash result", egp: E.pnl_result, _cls: "total" }, ...E.below_line.map((x) => ({ ...x, _cls: "sub" }))]}
            cols={[{ k: "Line", id: "line", tr: 1 }, { k: "EGP", id: "egp", num: 1, f: egp }]} />
          <p className="note">{t("Below the total: money taken out by owners and partners, and drawer shortfalls.")}</p>
        </details>
      </Section>
    </>
  );
}

// ---------- 2. Pricing ----------
function Pricing() {
  const { t, fx, say, period } = useApp();
  const P = D.pricing;
  const [chg, setChg] = useState(5);
  const R0 = sum(fx.items, (r) => r.rev), K = sum(fx.items, (r) => r.known), Cst = sum(fx.items, (r) => r.cost);
  const coverage = K / (R0 || 1), gm = K ? (K - Cst) / K : null;
  const fams = groupSum(fx.items, "family", ["rev", "known", "cost", "lines"]).sort(famOrder)
    .map((r) => ({ ...r, unknown: r.rev - r.known, coverage: r.known / (r.rev || 1), gm: r.known ? (r.known - r.cost) / r.known : null }));
  const maxRev = Math.max(...fams.map((f) => f.rev), 1);
  const newRev = K * (1 + chg / 100), newGm = newRev ? (newRev - Cst) / newRev : null;
  const [noCost, under] = P.guard;
  return (
    <>
      <Hero kick={period} tag="computed" lede={say("Where cost is missing, the margin we can see, prices that drift, and a price what-if.", "فين التكلفة ناقصة، والهامش اللي نقدر نشوفه، والأسعار اللي بتتغير، وتجربة تغيير السعر.")}>
        {say(<>Only <R>{pct(coverage)}</R> of item revenue has a recorded cost. For the rest, profit is unknown.</>, <><R>{pct(coverage)}</R> بس من إيراد الأصناف ليه تكلفة متسجلة. الباقي ربحه مجهول.</>)}
      </Hero>
      <CostWork />

      <Section title={say(<>Cost is recorded for <B>{egp(K)}</B> of <B>{egp(R0)} EGP</B> item revenue. The target is 90%.</>, <>التكلفة متسجلة لـ <B>{egp(K)}</B> من <B>{egp(R0)} جنيه</B> إيراد أصناف. الهدف 90%.</>)}
        sub={say("Each bar is a product family: blue part has a recorded cost, grey part has none.", "كل عمود = عيلة منتجات: الجزء الأزرق ليه تكلفة، والرمادي مالوش.")}>
        <Legend items={[["Cost recorded", C.s1], ["No cost recorded", C.none]]} />
        {fams.length ? (
          <div className="stack-list">
            {fams.map((f) => (
              <div className="stack-row" key={f.family} title={`${t(f.family)}: ${egp(f.rev)} · ${f.lines} ${t("lines")}`}>
                <span className="lab">{t(f.family)}</span>
                <span className="stack-track"><span className="stack" style={{ width: `${(100 * f.rev) / maxRev}%` }}>
                  <i style={{ flex: Math.max(f.known, 0), background: C.s1 }} /><i style={{ flex: Math.max(f.unknown, 0), background: C.none }} />
                </span></span>
                <span className="val">{pct(f.coverage)}<span>{compact(f.rev)}</span></span>
              </div>
            ))}
          </div>
        ) : <Empty />}
      </Section>

      <Section tag="scenario" title={say(<>On the part we can see, gross margin is <B>{pct(gm)}</B>.</>, <>على الجزء اللي نقدر نشوفه، هامش الربح <B>{pct(gm)}</B>.</>)}
        sub={say("Move the slider: what if all prices on that part changed by the same %, and customers bought the same quantities?", "حرّك المؤشر: لو كل الأسعار على الجزء ده اتغيرت بنفس النسبة، والزباين اشتروا نفس الكميات؟")}>
        <div className="whatif">
          <div className="wi-top"><span>{t("Price change")}</span><b className="num">{chg > 0 ? "+" : ""}{chg}%</b></div>
          <input type="range" min={-20} max={20} step={1} value={chg} onChange={(e) => setChg(+e.target.value)} aria-label={t("Price change")} />
          <div className="wi-scale"><span>−20%</span><span>0</span><span>+20%</span></div>
          <div className="wi-grid">
            <div><span>{t("Gross margin today")}</span><b className="num">{pct(gm)}</b></div>
            <div><span>{t("Gross margin after")}</span><b className="num" style={{ color: newGm >= gm ? "var(--teal)" : "var(--serious)" }}>{pct(newGm)}</b></div>
            <div><span>{t("Gross profit today")}</span><b className="num">{egp(K - Cst)}</b></div>
            <div><span>{t("Change in gross profit")}</span><b className="num">{newRev - K >= 0 ? "+" : ""}{egp(newRev - K)}</b></div>
          </div>
          <p className="note">{t("Real demand may drop when prices go up; this is a ceiling, not a promise.")}</p>
        </div>
        <details><summary>{say("Show margin per family", "اعرض الهامش لكل عيلة")}</summary>
          <Table file="margin_per_family" rows={fams} cols={[{ k: "Family", id: "family", tr: 1 }, { k: "Lines", id: "lines", num: 1 }, { k: "Revenue", id: "rev", num: 1, f: egp }, { k: "Cost known", id: "coverage", num: 1, f: pct }, { k: "Margin", id: "gm", num: 1, f: pct }]} />
        </details>
      </Section>

      <Section fixed tag="computed" title={say(<><B>{under.n}</B> lines were sold more than 20% under the product's usual price, <B>{egp(under.egp)} EGP</B> in total.</>, <><B>{under.n}</B> سطر اتباعوا أقل من السعر المعتاد بأكتر من 20%، بإجمالي <B>{egp(under.egp)} جنيه</B>.</>)}
        sub={say("Small in money. The bigger issue is the same product sold at very different prices:", "صغيرين في الفلوس. المشكلة الأكبر إن نفس المنتج بيتباع بأسعار مختلفة جدًا:")}>
        <Table file="price_spread" rows={P.spread} cols={[{ k: "Product", id: "name", ar: 1 }, { k: "Sold", id: "n", num: 1 }, { k: "Lowest", id: "lo", num: 1, f: egp }, { k: "Usual", id: "median", num: 1, f: egp }, { k: "Highest", id: "hi", num: 1, f: egp }]} />
        <p className="note">{t("Extreme gaps (10 vs 750 for the same toy) look like a whole bundle typed as one unit price")} <Tag t="hypothesis" /></p>
      </Section>

      <Section fixed title={say(<>A check at invoice time would have flagged <R>{fmt(noCost.n)}</R> lines saved with no cost.</>, <>فحص وقت الفاتورة كان هيمسك <R>{fmt(noCost.n)}</R> سطر اتسجلوا من غير تكلفة.</>)}
        sub={say("The invoice guardrail runs in n8n when a line is saved. Old invoices are never changed.", "حارس الفاتورة بيشتغل في n8n وقت تسجيل السطر. الفواتير القديمة مابتتغيّرش.")}>
        <Table plain rows={P.guard} cols={[{ k: "Check", id: "rule", tr: 1 }, { k: "Lines", id: "n", num: 1 }, { k: "EGP", id: "egp", num: 1, f: egp }, { k: "Action", id: "action", tr: 1 }]} />
      </Section>

      <Section fixed title={say(<><B>{P.kpis[3].value}</B> catalog entries have a price of zero or less, or a cost above the price.</>, <><B>{P.kpis[3].value}</B> منتج في الكتالوج سعره صفر أو أقل، أو تكلفته أعلى من سعره.</>)}>
        <details><summary>{say("Show the entries to fix", "اعرض المنتجات اللي محتاجة تصليح")}</summary>
          <Table file="catalog_to_fix" rows={P.catalog} cols={[{ k: "Product", id: "name", ar: 1 }, { k: "Price", id: "price", num: 1, f: egp }, { k: "Cost", id: "cost", num: 1, f: egp }]} />
        </details>
      </Section>
    </>
  );
}

// ---------- 3. Customers ----------
function Customers() {
  const { t, lang, F, say, period } = useApp();
  const U = D.customers;
  const [kOcc, kDep, kSet, kAdd] = U.kpis;
  const MIXC = { "Boy (baby blue)": C.s1, "Girl (rose)": C.s2, "Both colours": "#8c7bd0", "No colour in item names": C.none };
  const STC = ["var(--serious)", "var(--warn)", C.s1, C.none];
  const keep = (no) => { const r = INV_BY_NO[no]; return r && r.day >= F.from && r.day <= F.to && (F.rep === "All" || r.rep === F.rep); };
  const reminders = U.reminders.filter((r) => keep(r.number)).map((r) => ({ ...r, rep: INV_BY_NO[r.number].rep }));
  const open = INV.filter((r) => r.open > 0.005 && keep(r.number));
  const stages = STAGES.map((s) => { const rs = open.filter((r) => stageOf(r.age) === s); return { stage: s, n: rs.length, egp: sum(rs, (r) => r.open) }; });
  const due = stages.slice(0, 3);
  const totSize = sum(U.sizes, (s) => s.value);
  const large = U.sizes[2];
  const mixTot = sum(U.mix, (m) => m.value);
  const noCol = U.mix.find((m) => m.mix === "No colour in item names");
  const ph = U.phones;
  const rf = U.rfm;
  return (
    <>
      <Hero kick={period} tag="computed" lede={say("Here a customer is an occasion, not a subscription: one family, one new baby, one order (sometimes with a small add-on).", "العميل هنا = مناسبة مش اشتراك: عيلة واحدة، ومولود واحد، وأوردر واحد (وأحيانًا إضافة صغيرة).")}>
        {say(<><B>{fmt(kOcc.value)}</B> occasions in six weeks. Families usually pay a <B>{kDep.raw}</B> deposit and the rest within <B>{kSet.raw} days</B>.</>,
             <><B>{fmt(kOcc.value)}</B> مناسبة في 6 أسابيع. العيلة بتدفع عربون <B>{kDep.raw}</B> عادةً، وبتكمّل الباقي في <B>{kSet.raw} يوم</B>.</>)}
      </Hero>
      <CollectionWork />

      <Section title={say(<><O>{sum(due, (s) => s.n)}</O> open invoices need a reminder or a call now: <B>{egp(sum(due, (s) => s.egp))} EGP</B>.</>, <><O>{sum(due, (s) => s.n)}</O> فاتورة مفتوحة محتاجة تذكير أو مكالمة دلوقتي: <B>{egp(sum(due, (s) => s.egp))} جنيه</B>.</>)}
        sub={t("n8n sends a WhatsApp reminder on day 3 and day 7, and alerts the rep after day 14.")}>
        <Bars rows={stages} label={(r) => t(r.stage)} value={(r) => r.egp} lw={170} extra={(r) => `${r.n} ${t("inv.")}`} color={(r, i) => STC[i]} />
        <div className="warnbox"><b>{t("before go-live")}: {ph.with_phone} {t("of")} {ph.customers} {t("customers have a usable phone in this copy")}</b>
          {ph.masked} {t("numbers are masked (TEST / XXX / TEL: patterns), likely for this data export")} <Tag t="hypothesis" />. {t("The reminder flow reads the real numbers from the live system; the other")} {ph.customers - ph.masked} {t("are empty, so the phone field should be required.")}</div>
        <details><summary>{say(`Show who to remind (${reminders.length})`, `اعرض مين نفكّره (${reminders.length})`)}</summary>
          <Table file="balance_reminders" rows={reminders} cols={[{ k: "Invoice", id: "number" }, { k: "Customer", id: "customer", ar: 1 }, { k: "Rep", id: "rep", tr: 1 }, { k: "Days", id: "age", num: 1 }, { k: "Owed", id: "balance", num: 1, f: egp }, { k: "Stage", id: "stage", tr: 1 }]} />
        </details>
      </Section>

      <Section fixed tag="computed" title={say(<>RFM: <B>{pct(rf.one_occasion_share)}</B> of customers bought for one occasion only, so frequency can't rank them. We segment by recency, value and what's still owed.</>,
             <>RFM: <B>{pct(rf.one_occasion_share)}</B> من العملاء اشتروا لمناسبة واحدة بس، فالـ frequency مش هيفرّق بينهم. فقسّمناهم بآخر شراء والقيمة والباقي عليهم.</>)}
        sub={say(`${rf.customers} customers, as of 21 Nov. Recency median ${Math.round(rf.r_median)} days · value median ${egp(rf.m_median)} EGP · "big" = top third (> ${egp(rf.m_hi)}).`,
                 `${rf.customers} عميل لحد 21 نوفمبر. آخر شراء median ${Math.round(rf.r_median)} يوم · القيمة median ${egp(rf.m_median)} جنيه · «كبيرة» = التلت الأعلى (> ${egp(rf.m_hi)}).`)}>
        <div className="two">
          <div><h3>{t("Frequency (F): occasions per customer")}</h3><Bars rows={rf.f_dist} label={(r) => (lang === "ar" ? r.label_ar : r.label)} value={(r) => r.n} text={(r) => fmt(r.n)} lw={110} /></div>
          <div><h3>{t("Orders per customer")}</h3><Bars rows={rf.orders_dist} label={(r) => (lang === "ar" ? r.label_ar : r.label)} value={(r) => r.n} text={(r) => fmt(r.n)} lw={110} /></div>
        </div>
        <Table file="rfm_segments" plain rows={rf.segments.map((s) => ({ ...s, seg: lang === "ar" ? s.segment_ar : s.segment, act: lang === "ar" ? s.action_ar : s.action }))}
          cols={[{ k: "Segment", id: "seg" }, { k: "Customers", id: "n", num: 1 }, { k: "Spent", id: "value", num: 1, f: egp }, { k: "Owed", id: "open", num: 1, f: egp }, { k: "Next best action", id: "act" }]} />
        <p className="note">{t("Segments and counts are computed; the actions are suggestions to test with the owner")} <Tag t="hypothesis" /></p>
      </Section>

      <Section fixed title={say(<>Large occasions are a third of all occasions but bring <B>{pct(large.value / totSize)}</B> of the money.</>, <>المناسبات الكبيرة تلت العدد، بس بتجيب <B>{pct(large.value / totSize)}</B> من الفلوس.</>)}
        sub={say("Occasions split in three equal groups by total spent.", "المناسبات متقسمة 3 مجموعات متساوية حسب الإجمالي.")}>
        <Bars rows={U.sizes} label={(r) => (lang === "ar" ? r.size_ar : r.size)} value={(r) => r.value} lw={170} text={(r) => compact(r.value)} extra={(r) => `${r.n} ${t("occ.")}`} color={(r, i) => C.seq[i + 1]} />
      </Section>

      <Section fixed title={say(<>Only <B>{kAdd.raw}</B> of occasions add a second order, and it comes within a day.</>, <><B>{kAdd.raw}</B> بس من المناسبات فيها أوردر تاني، وبييجي خلال يوم.</>)}
        sub={say("Next best action: offer the missing pieces (favors, cards, balloons) the day after the order.", "الخطوة الأفضل: اعرضي القطع الناقصة (توزيعات، كروت، بلالين) تاني يوم الأوردر.")}>
        <div className="duo">
          <div><span>{t("First order (median)")}</span><b className="num">{egp(U.addon.first)}</b></div>
          <div><span>{t("Add-on order (median)")}</span><b className="num">{egp(U.addon.addon)}</b></div>
        </div>
        <p className="note">{t("Excluded: one account with")} {U.counter.n} {t("invoices")} ({egp(U.counter.egp)} {t("EGP")}) {t("in 10 days, likely a counter or reseller account")} <Tag t="hypothesis" /></p>
      </Section>

      <Section fixed title={say(<>The typical deposit is <B>{kDep.raw}</B> of the invoice, and the balance comes in after a median of <B>{kSet.raw} days</B>.</>, <>العربون المعتاد <B>{kDep.raw}</B> من الفاتورة، والباقي بييجي بعد <B>{kSet.raw} يوم</B> (median).</>)}
        sub={say("Invoices paid in two or more steps.", "الفواتير اللي اتدفعت على مرحلتين أو أكتر.")}>
        <div className="two">
          <div><h3>{t("Deposit paid up front")}</h3><BarsV data={U.deposit_hist} /></div>
          <div><h3>{t("Time to pay the balance")}</h3><BarsV data={U.settle_hist} /></div>
        </div>
      </Section>

      <Section fixed title={say(<><R>{pct(noCol.value / mixTot)}</R> of occasion money has no colour in the item names, so boy/girl demand is only partly visible.</>, <><R>{pct(noCol.value / mixTot)}</R> من فلوس المناسبات أصنافها مافيهاش لون، فطلب الولد/البنت باين جزئيًا بس.</>)}
        sub={t("Most item names carry no colour. Recording it at order time makes stock planning possible (App 5).")}>
        <Bars rows={U.mix} label={(r) => t(r.mix)} value={(r) => r.value} lw={170} text={(r) => compact(r.value)} extra={(r) => `${r.n} ${t("occ.")}`} color={(r) => MIXC[r.mix]} />
      </Section>
    </>
  );
}

// ---------- 4. Treasury ----------
function Treasury() {
  const { t, mon, say } = useApp();
  const T = D.treasury;
  const tot = T.classes.reduce((a, r) => ({ n: a.n + r.n, true: a.true + r.true, table: a.table + r.table }), { n: 0, true: 0, table: 0 });
  const weekly = T.weekly.map((w) => ({ ...w, label: mon(w.label) }));
  const edits = sum(T.by_user, (u) => u.n), topU = T.by_user[0];
  const exp0 = T.expenses[0];
  return (
    <>
      <Hero kick={say("Full period · 9 Oct – 21 Nov", "الفترة كلها · 9 أكتوبر – 21 نوفمبر")} tag="computed"
        lede={say("The cash book rebuilt from the audit log, every money edit, and what is owed to suppliers.", "دفتر الكاش متبني من الـ audit log، وكل تعديل فلوس، واللي علينا للموردين.")}>
        {say(<>The treasury table says <R>{egp(tot.table)} EGP</R> came in. The audit log says <B>{egp(tot.true)}</B>.</>, <>جدول الخزنة بيقول إن اللي دخل <R>{egp(tot.table)} جنيه</R>. الـ audit log بيقول <B>{egp(tot.true)}</B>.</>)}
      </Hero>
      <TreasuryWork />

      <Section title={say(<>Almost all of the gap, <R>{compact(T.classes[0].table - T.classes[0].true)}</R>, sits in {T.classes[0].n} order balances collected with no invoice link.</>, <>تقريبًا كل الفرق، <R>{compact(T.classes[0].table - T.classes[0].true)}</R>، في {T.classes[0].n} تحصيل باقي أوردرات من غير ربط بفاتورة.</>)}
        sub={say("Each of the " + tot.n + " treasury additions, by what it really is, next to what the audit log recorded.", "كل إضافة من الـ " + tot.n + " حسب حقيقتها، جنب اللي الـ audit log سجّله.")}>
        <Table plain rows={[...T.classes, { label: "Total", ...tot, _cls: "total" }]}
          cols={[{ k: "Entry type", id: "label", tr: 1 }, { k: "Rows", id: "n", num: 1 }, { k: "Audit log", id: "true", num: 1, f: egp }, { k: "Table shows", id: "table", num: 1, f: egp }]} />
      </Section>

      <Section title={say(<><B>{edits}</B> money edits and deletes, <R>{pct(topU.n / edits)}</R> of them by one user, and none approved.</>, <><B>{edits}</B> تعديل ومسح فلوس، <R>{pct(topU.n / edits)}</R> منهم من مستخدم واحد، ومفيش ولا موافقة.</>)}
        sub={say("A maker-checker step in n8n sends every money edit over 1,000 EGP to the owner first.", "خطوة maker-checker في n8n بتبعت أي تعديل فلوس فوق 1,000 جنيه للمالك الأول.")}>
        <div className="two">
          <div><h3>{t("Money edits by user")}</h3><Bars rows={T.by_user} label={(r) => t(r.user)} value={(r) => r.n} lw={80} text={(r) => r.n} extra={(r) => `${compact(r.egp)}`} /></div>
          <div><h3>{t("Money edits by type")}</h3><Bars rows={T.by_action} label={(r) => t(r.label)} value={(r) => r.n} lw={150} text={(r) => r.n} title={(r) => `${t(r.label)}: ${egp(r.egp)}`} /></div>
        </div>
      </Section>

      <Section title={say("What the daily close and the approval step will fix", "اللي التقفيل اليومي وخطوة الموافقة هيصلحوه")}>
        <Alerts items={T.alerts} />
      </Section>

      <Section title={say("Cash in and cash out per week", "الداخل والخارج في الأسبوع")} sub={say("Payments, treasury additions, expenses and partner flows. * = week not finished.", "تحصيلات وإضافات خزنة ومصروفات وحركة الشركا. * = أسبوع لسه ماخلصش.")}>
        <Weekly data={weekly} a={{ key: "in", name: "Cash in" }} b={{ key: "out", name: "Cash out" }} height={260} />
        <details><summary>{say("Show the running total", "اعرض المجموع التراكمي")}</summary>
          <div className="ltr">
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={T.cum} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke={C.grid} />
                <XAxis dataKey="day" tickFormatter={(d) => d.slice(5)} tickLine={false} axisLine={{ stroke: C.axis }} minTickGap={40} />
                <YAxis tickFormatter={compact} tickLine={false} axisLine={false} width={44} />
                <Tooltip content={<ChartTip />} />
                <Line dataKey="v" name={t("Cumulative net")} stroke={C.s1} strokeWidth={2} dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </details>
      </Section>

      <Section title={say(<>The biggest expense is {exp0.category}: <B>{egp(exp0.egp)} EGP</B>.</>, <>أكبر مصروف هو {t(exp0.category)}: <B>{egp(exp0.egp)} جنيه</B>.</>)}
        sub={t("Rule-based taxonomy of the free-text reasons")}>
        <Bars rows={T.expenses} label={(r) => t(r.category)} value={(r) => r.egp} lw={170} text={(r) => compact(r.egp)} title={(r) => `${r.n} ${t("entries")}`} />
      </Section>

      <Section tag="hypothesis" title={say(<>The shop still owes suppliers about <B>{egp(T.kpis[3].value)} EGP</B>.</>, <>المحل لسه عليه للموردين حوالي <B>{egp(T.kpis[3].value)} جنيه</B>.</>)}
        sub={t("Latest “remaining” amount written in each supplier's payment note. To be confirmed by the shop.")}>
        <Bars rows={T.suppliers} label={(r) => r.supplier} value={(r) => r.owed} lw={190} ar extra={(r) => `${t("paid")} ${compact(r.paid)}`} />
      </Section>
    </>
  );
}

// ---------- 5. Forecast ----------
function Forecast() {
  const { t, lang, L, mon, say } = useApp();
  const Fc = D.forecast;
  const series = Fc.series.map((s) => ({ ...s, label: mon(s.label) }));
  const daily = Fc.daily.map((d) => ({ ...d, day: mon(d.day) }));
  const dow = Fc.dow.map((d) => ({ ...d, day: t(d.day) }));
  const mix = Fc.mix.map((m) => ({ ...m, label: mon(m.label) }));
  const band = Fc.series[Fc.series.length - 1].band;
  const best = [...Fc.dow].sort((a, b) => b.mean - a.mean)[0];
  const zeroDays = Fc.dow.filter((d) => d.zero).map((d) => t(d.day));
  const xs = Fc.spikes.map((s) => s.x);
  const [lo, hi] = Fc.kpis[3].raw.split("–");
  return (
    <>
      <Hero kick={say("Full period · next 7 days", "الفترة كلها · الـ 7 أيام الجايين")} tag="scenario"
        lede={say("A simple forecast tested on past weeks. With six weeks of history the range is wide, and it is shown as it is.", "توقع بسيط متجرّب على الأسابيع اللي فاتت. بـ 6 أسابيع بس المدى واسع، ومعروض زي ما هو.")}>
        {say(<>Next week will probably bring about <B>{egp(Fc.kpis[0].value)} EGP</B> of invoiced sales, somewhere between {egp(band[0])} and {egp(band[1])}.</>,
             <>الأسبوع الجاي غالبًا هيجيب حوالي <B>{egp(Fc.kpis[0].value)} جنيه</B> مبيعات بفاتورة، في حدود {egp(band[0])} لـ {egp(band[1])}.</>)}
      </Hero>
      <PurchasePlan />

      <Section title={say(<>Each past week was predicted from the weeks before it. The chosen method missed by <B>{Fc.kpis[1].raw}</B> on average.</>, <>كل أسبوع فات اتوقّع من الأسابيع اللي قبله. الطريقة المختارة غلطت بـ <B>{Fc.kpis[1].raw}</B> في المتوسط.</>)}
        sub={say("Bars: actual. Rose line: what the method predicted before the week happened. Light blue: forecast and its range.", "الأعمدة: الفعلي. الخط الروز: توقع الطريقة قبل الأسبوع. الأزرق الفاتح: التوقع ومداه.")}>
        <Legend items={[["Actual", C.s1], ["Backtest prediction", C.s2], ["Forecast and range", C.soft]]} />
        <div className="chart-box ltr" style={{ minHeight: 290 }}>
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={series} margin={{ top: 22, right: 6, left: 0, bottom: 0 }} barCategoryGap="30%">
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="label" tickLine={false} axisLine={{ stroke: C.axis }} />
              <YAxis tickFormatter={compact} tickLine={false} axisLine={false} width={44} />
              <Tooltip content={<ChartTip />} cursor={{ fill: "rgba(0,0,0,0.03)" }} />
              <Area dataKey="band" name={t("Forecast range")} stroke="none" fill={C.soft} fillOpacity={0.3} isAnimationActive={false} />
              <Bar dataKey="actual" name={t("Actual")} fill={C.s1} radius={[5, 5, 0, 0]} maxBarSize={40} isAnimationActive={false}>
                <LabelList dataKey="actual" position="top" formatter={(v) => (v == null ? "" : compact(v))} className="bar-lab" />
              </Bar>
              <Bar dataKey="so_far" name={t("So far (2 days)")} fill={C.s1} fillOpacity={0.4} radius={[5, 5, 0, 0]} maxBarSize={40} isAnimationActive={false} />
              <Line dataKey="model" name={t("Backtest prediction")} stroke={C.s2} strokeWidth={2} dot={{ r: 3, fill: C.s2 }} isAnimationActive={false} connectNulls={false} />
              <Line dataKey="fc" name={t("Forecast")} stroke={C.s1} strokeWidth={2} strokeDasharray="5 4" dot={{ r: 3 }} isAnimationActive={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
        <details><summary>{say("Compare the four methods", "قارن الـ 4 طرق")}</summary>
          <Table plain rows={Fc.models.map((m) => ({ ...m, model: L(m, "model"), _cls: m.best ? "total" : "" }))} cols={[{ k: "Method", id: "model" }, { k: "Avg miss", id: "mape", num: 1, f: pct }, { k: "Worst miss", id: "worst", num: 1, f: pct }, { k: "Avg miss EGP", id: "mae", num: 1, f: egp }]} />
          <p className="note">{t("Only 6 full weeks of history: no seasonality (Eid, school, summer) can be learned yet. The range is the widest miss seen in the backtest. Re-run weekly as data grows.")}</p>
        </details>
      </Section>

      <Section tag="computed" title={say(<><O>{Fc.spikes.length}</O> days sold {Math.min(...xs).toFixed(1)}–{Math.max(...xs).toFixed(1)}× a normal day, with no warning.</>, <><O>{Fc.spikes.length}</O> أيام باعوا {Math.min(...xs).toFixed(1)}–{Math.max(...xs).toFixed(1)}× اليوم العادي، من غير مقدمات.</>)}
        sub={say(`Orange = above the normal range (${compact(Fc.hi)}). A daily n8n alert tells the owner the same evening.`, `البرتقالي = فوق المدى الطبيعي (${compact(Fc.hi)}). تنبيه n8n يومي يعرّف المالك نفس الليلة.`)}>
        <div className="ltr">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={daily} margin={{ top: 8, right: 4, left: 0, bottom: 0 }} barCategoryGap="20%">
              <CartesianGrid vertical={false} stroke={C.grid} />
              <XAxis dataKey="day" tickLine={false} axisLine={{ stroke: C.axis }} minTickGap={30} />
              <YAxis tickFormatter={compact} tickLine={false} axisLine={false} width={44} />
              <Tooltip content={<ChartTip />} cursor={{ fill: "rgba(0,0,0,0.03)" }} />
              <ReferenceLine y={Fc.hi} stroke="var(--serious)" strokeDasharray="4 4" />
              <Bar dataKey="v" name={t("Invoiced sales")} isAnimationActive={false} radius={[3, 3, 0, 0]}>
                {daily.map((d) => <Cell key={d.day} fill={d.spike ? "var(--serious)" : C.s1} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Section>

      <Section tag="computed" title={say(<>The boy share swings from <B>{lo}</B> to <B>{hi}</B> from week to week.</>, <>نسبة الولد بتتقلب من <B>{lo}</B> لـ <B>{hi}</B> من أسبوع للتاني.</>)}
        sub={say("Buy baby-blue and rose stock from the recent mix, not a fixed 50/50.", "شراء ستوك اللبني والروز يمشي على الـ mix الأخير، مش 50/50 ثابت.")}>
        <Weekly data={mix} a={{ key: "boy", name: "Boy (baby blue)" }} b={{ key: "girl", name: "Girl (rose)" }} height={230} />
      </Section>

      <Section tag="computed" title={say(<>{FULLDAY[best.day]} is the strongest day on average; {Fc.dow.filter((d) => d.zero).map((d) => FULLDAY[d.day] + "s").join(" and ")} often sell nothing.</>, <>{t(best.day)} أقوى يوم في المتوسط؛ و{zeroDays.join(" و")} كتير بيعدّوا من غير مبيعات.</>)}>
        <Bars rows={dow} label={(r) => r.day} value={(r) => r.mean} lw={lang === "ar" ? 70 : 50} text={(r) => compact(r.mean)} extra={(r) => (r.zero ? `${r.zero} ${t("zero")}` : "")} />
      </Section>

      <Section title={say("Anomaly alerts, run daily in n8n", "تنبيهات الحاجات الشاذة، يوميًا في n8n")}>
        <Alerts items={Fc.alerts} />
      </Section>
    </>
  );
}

// ---------- 6. Data quality ----------
function Quality() {
  const { t, say } = useApp();
  const Q = D.quality;
  return (
    <>
      <Hero kick={say("Foundation · trusted data layer", "الأساس · طبقة الداتا الموثوقة")} tag="computed"
        lede={say("The raw database is never edited. Every repair is logged with its rule, evidence and confidence.", "الداتابيز الأصلية مابتتعدلش. كل تصليح متسجل بالقاعدة والدليل ودرجة الثقة.")}>
        {say(<>Nothing in the shop's database was changed: <B>{fmt(Q.repairs)}</B> repairs are logged next to the original values, and <B>{Q.verify.ok}/{Q.verify.n}</B> key numbers were re-checked a second way.</>,
             <>مفيش حاجة في داتابيز المحل اتغيرت: <B>{fmt(Q.repairs)}</B> تصليح متسجلين جنب القيم الأصلية، و<B>{Q.verify.ok}/{Q.verify.n}</B> رقم أساسي اتراجعوا بطريقة تانية.</>)}
      </Hero>
      <NameWork />
      <Section title={say("What the trusted data layer fixed or flagged", "اللي طبقة الداتا الموثوقة صلحته أو علّمت عليه")}>
        <Table file="data_quality_before_after" rows={Q.before_after} cols={[{ k: "Check", id: "check", tr: 1 }, { k: "Before", id: "before", num: 1, f: fmt }, { k: "After", id: "after", num: 1, f: fmt }, { k: "Action", id: "action", tr: 1 }]} />
      </Section>
      <Section title={say(<>Product names went from <B>{Q.names.raw}</B> to <B>{Q.names.clean}</B>, with <B>{Q.eval.fp}</B> wrong merges in testing.</>, <>أسماء المنتجات نزلت من <B>{Q.names.raw}</B> لـ <B>{Q.names.clean}</B>، و<B>{Q.eval.fp}</B> دمج غلط في الاختبار.</>)}
        sub={`${t("Product-name model:")} ${Q.eval.fp} ${t("wrong merges and")} ${Q.eval.fn} ${t("missed merges on")} ${Q.eval.pairs} ${t("labelled test pairs. Uncertain cases are sent to review, never merged automatically.")}`}>
        <Legend items={[["repair", C.s1], ["flag", C.s2]]} />
        <Bars rows={Q.rules} label={(r) => r.rule.replace(/_/g, " ")} value={(r) => r.n} lw={220} text={(r) => fmt(r.n)} color={(r) => (r.kind === "flag" ? C.s2 : C.s1)} />
      </Section>
    </>
  );
}

// ---------- shell ----------
const PAGES = [
  { id: "exec", nav: "Executive", el: Executive, filtered: true },
  { id: "pricing", nav: "Pricing & profit", el: Pricing, filtered: true },
  { id: "customer", nav: "Customers", el: Customers, filtered: true },
  { id: "treasury", nav: "Treasury", el: Treasury },
  { id: "forecast", nav: "Forecast", el: Forecast },
  { id: "quality", nav: "Data quality", el: Quality },
  { id: "log", nav: "Decisions", el: Decisions },
];
function Decisions() { return <DecisionLog />; }
const ALL = { from: FX.start, to: FX.end, rep: "All" };
const PRESETS = [["All 6 weeks", FX.start], ["Last 4 weeks", addDays(FX.end, -27)], ["Last 2 weeks", addDays(FX.end, -13)]];
const MONTHS_AR = { Oct: "أكتوبر", Nov: "نوفمبر", Dec: "ديسمبر" };
const store = { get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* file:// */ } } };

function FilterBar({ show }) {
  const { t, F, setF, active } = useApp();
  if (!show) return null;
  const set = (k) => (e) => { const v = e.target.value; if (v) setF((f) => ({ ...f, [k]: v })); };
  return (
    <div className="filters">
      <div className="presets">
        {PRESETS.map(([k, from]) => <button key={k} className={`seg${F.from === from && F.to === FX.end ? " on" : ""}`} onClick={() => setF((f) => ({ ...f, from, to: FX.end }))}>{t(k)}</button>)}
      </div>
      <label className="fld">{t("From")}<input type="date" value={F.from} min={FX.start} max={F.to} onChange={set("from")} /></label>
      <label className="fld">{t("To")}<input type="date" value={F.to} min={F.from} max={FX.end} onChange={set("to")} /></label>
      <label className="fld">{t("Rep")}
        <select value={F.rep} onChange={(e) => setF((f) => ({ ...f, rep: e.target.value }))}>
          <option value="All">{t("All reps")}</option>
          {FX.reps.map((r) => <option key={r} value={r}>{t(r)}</option>)}
        </select>
      </label>
      {active && <button className="seg reset" onClick={() => setF(ALL)}>{t("Reset")} ✕</button>}
    </div>
  );
}

export default function App() {
  const [page, setPage] = useState(() => (PAGES.find((p) => p.id === location.hash.slice(1)) || PAGES[0]).id);
  const [lang, setLang] = useState(() => store.get("amira.lang") || "en");
  const [F, setF] = useState(ALL);
  const P = PAGES.find((p) => p.id === page);
  const go = (id) => { setPage(id); try { history.replaceState(null, "", "#" + id); } catch (e) { /* file:// */ } window.scrollTo(0, 0); };
  useEffect(() => {
    const on = () => { const p = PAGES.find((x) => x.id === location.hash.slice(1)); if (p) setPage(p.id); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => { document.documentElement.lang = lang; document.documentElement.dir = lang === "ar" ? "rtl" : "ltr"; store.set("amira.lang", lang); }, [lang]);
  const fx = useMemo(() => {
    const inDay = (d) => d >= F.from && d <= F.to;
    const inRep = (r) => F.rep === "All" || r === F.rep;
    return { inv: INV.filter((r) => inDay(r.day) && inRep(r.rep)), items: ITEMS.filter((r) => inDay(r.day) && inRep(r.rep)), off: OFF.filter((r) => inDay(r.day)) };
  }, [F]);
  const ctx = useMemo(() => {
    const t = (s) => (lang === "ar" && typeof s === "string" ? AR[s] ?? s : s);
    const L = (o, k) => (lang === "ar" ? o[k + "_ar"] ?? AR[o[k]] ?? o[k] : o[k]);
    const mon = (s) => (lang === "ar" && s ? s.replace(/Oct|Nov|Dec/g, (m) => MONTHS_AR[m]) : s);
    const say = (en, ar) => (lang === "ar" ? ar : en);
    const active = F.from !== ALL.from || F.to !== ALL.to || F.rep !== "All";
    const period = `${dayLabel(F.from, lang)} – ${dayLabel(F.to, lang)} 2026`;
    return { lang, t, L, mon, say, F, setF, fx, active, period };
  }, [lang, F, fx]);
  const { t, active, say } = ctx;
  return (
    <Ctx.Provider value={ctx}><OpsProvider>
      <div className={lang === "ar" ? "rtl" : ""} dir={lang === "ar" ? "rtl" : "ltr"}>
        <div className="bar"><div className="bar-in">
          <a className="brand" href="#exec" onClick={(e) => { e.preventDefault(); go("exec"); }} title={lang === "ar" ? "أميرة السبوع" : "Amira Al Sebou"}><img src={LOGO} alt={lang === "ar" ? "أميرة السبوع" : "Amira Al Sebou"} /></a>
          <nav className="nav">
            <RoleNav pages={PAGES} page={page} go={go} label={(p) => <>{t(p.nav)}{active && p.filtered && <i className="fdot" title={t("Filtered")} />}</>} />
          </nav>
          <Account page={page} go={go} />
          <div className="lang" role="group" aria-label="Language">
            <button className={lang === "en" ? "on" : ""} onClick={() => setLang("en")}>EN</button>
            <button className={lang === "ar" ? "on" : ""} onClick={() => setLang("ar")}>ع</button>
          </div>
        </div></div>
        <Main page={page}>
          <OpsStatus page={page} />
          <FilterBar show={P.filtered} />
          {active && !P.filtered && <div className="banner">{t("Filters change the Executive, Pricing and Customers pages. This page always shows the full period.")}</div>}
          <P.el />
        </Main>
          <div className="wrap foot"><div className="footer">{t("Computed = calculated from the shop's data · Scenario = depends on an assumption stated next to it · Hypothesis = to be confirmed by the owner.")}
            <br />{say(`Analysis read-only · decisions go to the ops tables only · built from the shop database · ${D.quality.verify.ok}/${D.quality.verify.n} key numbers re-checked · 0 rows deleted`, `التحليل للقراءة فقط · القرارات بتروح لجداول ops بس · متبني من داتابيز المحل · ${D.quality.verify.ok}/${D.quality.verify.n} رقم أساسي اتراجع · 0 صفوف اتمسحت`)}</div></div>
      </div>
      <Toast />
    </OpsProvider></Ctx.Provider>
  );
}
