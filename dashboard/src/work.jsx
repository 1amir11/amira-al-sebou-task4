// Work queues: the part of the dashboard that closes the problems, not only shows them.
// Live only when the page is opened through app/server.py (http://127.0.0.1:8765): you sign in with a role's PIN,
// the server sends only what that role may see, and every button writes one append-only decision row (who + when). Opened as a file, the dashboard
// stays the read-only analysis and these sections are not shown.
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { Section, Table, egp, fmt, useApp } from "./ui.jsx";

const OpsCtx = createContext(null);
export const useOps = () => useContext(OpsCtx) || {};
const LIVE = typeof location !== "undefined" && location.protocol.startsWith("http");
const AS_OF = "2026-11-21"; // last day in the data, so the demo matches the analysis
const plus = (d, n) => { const x = new Date(d + "T00:00:00Z"); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
// toFixed alone rounds 46.05 down to 46.0 (floating point), so round half up first.
const r1 = (x) => (Math.round(x * 10 + 1e-7) / 10).toFixed(1);
const p1 = (v) => `${r1(100 * v)}%`;
const ddmm = (s) => (s ? `${s.slice(8, 10)}/${s.slice(5, 7)}` : "");
const stamp = (s) => { if (!s) return ""; const d = new Date(s); return d.toLocaleString("en-GB", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "Africa/Cairo" }); };
const store = { get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* ignore */ } } };

const tokenStore = { get: () => { try { return sessionStorage.getItem("amira.token"); } catch (e) { return null; } }, set: (v) => { try { v ? sessionStorage.setItem("amira.token", v) : sessionStorage.removeItem("amira.token"); } catch (e) { /* ignore */ } } };
const LISTS = ["collection", "costs", "edits", "offinvoice", "names", "log", "bags", "scoreboard"];
const norm = (j) => { for (const k of LISTS) j[k] = j[k] || []; return j; }; // the server sends only what the role may see

export function OpsProvider({ children }) {
  const { say } = useApp();
  const [S, setRaw] = useState(null);
  const [err, setErr] = useState(null);
  const [signin, setSignin] = useState(false); // live, but nobody signed in yet
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState(null);
  const [view, setViewRaw] = useState(() => store.get("amira.view") || "work");
  const setView = (v) => { setViewRaw(v); store.set("amira.view", v); window.scrollTo(0, 0); };
  const setS = (j) => setRaw(j ? norm(j) : null);
  const api = (path, opt = {}) => fetch(path, { ...opt, headers: { "Content-Type": "application/json", "X-Session": tokenStore.get() || "", ...(opt.headers || {}) } });
  const signedOut = (msg) => { tokenStore.set(null); setS(null); setSignin(true); if (msg) setToast({ bad: 1, text: msg }); };
  useEffect(() => {
    if (!LIVE) return;
    if (!tokenStore.get()) { setSignin(true); return; }
    api("api/state").then(async (r) => { const j = await r.json(); if (r.status === 401) return signedOut(); if (!r.ok) throw new Error(j.error); setS(j); }).catch((e) => setErr(String(e.message || e)));
  }, []);
  useEffect(() => { if (!toast) return; const id = setTimeout(() => setToast(null), 5000); return () => clearTimeout(id); }, [toast]);
  const login = async (role, pin) => {
    try {
      const r = await fetch("api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ role, pin }) });
      const j = await r.json();
      if (!r.ok) return { wrong_pin: say("Wrong PIN.", "الـ PIN غلط."), locked: say("Too many wrong tries. Wait a minute and try again.", "محاولات غلط كتير. استنّى دقيقة وجرّب تاني."), no_pin: say("No PIN is set for this role yet. Run: python app/server.py set-pin " + role, "لسه مفيش PIN للدور ده. شغّل: python app/server.py set-pin " + role) }[j.code] || j.error;
      tokenStore.set(j.token); setSignin(false); setS(j); return null;
    } catch (e) { return say("The local server is not answering.", "السيرفر المحلي مش بيرد."); }
  };
  const logout = async () => { try { await api("api/logout", { method: "POST" }); } catch (e) { /* ignore */ } signedOut(); };
  const decide = async (body, msg) => {
    setBusy(true);
    try {
      const r = await api("api/decide", { method: "POST", body: JSON.stringify(body) });
      const j = await r.json();
      if (r.status === 401) { signedOut(say("Your session ended. Sign in again.", "الجلسة خلصت. ادخل تاني.")); return false; }
      if (!r.ok) {
        const why = { no_invoice: say("No live invoice has that id, so nothing was saved.", "مفيش فاتورة شغالة بالرقم ده، فماتسجّلش حاجة."),
          missing: say("A value is missing, so nothing was saved.", "فيه قيمة ناقصة، فماتسجّلش حاجة."),
          not_allowed: say("This role is not allowed to take that decision, so nothing was saved.", "الدور ده مش مسموحله ياخد القرار ده، فماتسجّلش حاجة.") }[j.code];
        setToast({ bad: 1, text: why || say(`Not saved: ${j.error}`, `ماتسجّلش: ${j.error}`) }); return false;
      }
      const before = S;
      setS(j);
      setToast({ text: typeof msg === "function" ? msg(before, j) : msg });
      return true;
    } catch (e) { setToast({ bad: 1, text: say("The local server is not answering, so nothing was saved. Is python app/server.py still running?", "السيرفر المحلي مش بيرد، فماتسجّلش حاجة. python app/server.py لسه شغال؟") }); return false; } finally { setBusy(false); }
  };
  const actor = S ? S.me : null;
  const role = S && S.roles ? S.roles[actor] : null;
  const may = (key) => !!role && role.do.includes(key);
  const sees = (page, v) => !S || !role ? true : !!(role.see[page] && (!v || role.see[page].includes(v)));
  const locked = LIVE && !S && !err; // live: nothing is shown before a sign-in
  return <OpsCtx.Provider value={{ S, err, busy, decide, actor, toast, view, setView, may, sees, signin, login, logout, locked }}>{children}</OpsCtx.Provider>;
}

export const ROLE_NAMES = { owner: ["Owner", "المالك"], admin: ["Admin", "الأدمن"], online_rep: ["Online rep", "مندوب الأونلاين"] };

function SignIn() {
  const { login } = useOps();
  const { say, lang } = useApp();
  const [role, setRole] = useState(() => store.get("amira.role") || "owner");
  const [pin, setPin] = useState("");
  const [msg, setMsg] = useState(null);
  const [wait, setWait] = useState(false);
  const go = async (e) => {
    e.preventDefault(); if (!pin) return;
    setWait(true); store.set("amira.role", role);
    const m = await login(role, pin); setWait(false);
    if (m) { setMsg(m); setPin(""); }
  };
  return (
    <form className="signin" onSubmit={go}>
      <div className="kick">{say("Amira Al Sebou · dashboard", "أميرة السبوع · الداشبورد")}</div>
      <h1 className="hero">{say("Sign in with your role's PIN", "ادخل بالـ PIN بتاع دورك")}</h1>
      <p className="lede">{say("Each role sees only its own pages and decisions. Every decision is saved under the role that signed in.", "كل دور بيشوف صفحاته وقراراته بس، وكل قرار بيتسجّل باسم الدور اللي داخل.")}</p>
      <div className="presets signin-roles">{Object.entries(ROLE_NAMES).map(([k, l]) => <button type="button" key={k} className={`seg${role === k ? " on" : ""}`} onClick={() => { setRole(k); setMsg(null); }}>{l[lang === "ar" ? 1 : 0]}</button>)}</div>
      <div className="signin-row">
        <input type="password" inputMode="numeric" autoComplete="current-password" maxLength={8} placeholder="PIN" value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} aria-label="PIN" autoFocus />
        <button className="q-btn primary" disabled={wait || !pin}>{say("Sign in", "ادخل")}</button>
      </div>
      {msg && <p className="signin-err">{msg}</p>}
    </form>
  );
}

// ---------- shell pieces ----------
// One page = one view at a time: the work that closes the problem, or the analysis behind it.
// In the analysis, the first 3 sections are open; the rest wait behind "Show more details".
const OPEN_SECTIONS = 3;
export function Main({ page, children }) {
  const { S, view, sees, signin, locked } = useOps();
  const { say } = useApp();
  const ref = useRef(null);
  const [more, setMore] = useState({});
  const [n, setN] = useState(0);
  useEffect(() => {
    const el = ref.current; if (!el) return;
    const secs = [...el.querySelectorAll(":scope > section.sec")];
    secs.forEach((x, i) => (i >= OPEN_SECTIONS ? x.setAttribute("data-extra", "") : x.removeAttribute("data-extra")));
    setN(secs.length);
  });
  if (signin) return <main className="wrap signin-main"><SignIn /></main>;
  if (locked) return <main className="wrap" />;
  if (S && !sees(page)) return <main className="wrap" />; // a page this role may not open: the nav sends it to its own
  const v = !S ? "analysis" : page === "log" ? "work" : sees(page, view) ? view : view === "work" ? "analysis" : "work";
  const open = !!more[page];
  return (
    <main ref={ref} className={`wrap view-${v}${open ? "" : " less"}`}>
      {children}
      {v === "analysis" && n > OPEN_SECTIONS && (
        <button className="more-sec" onClick={() => setMore({ ...more, [page]: !open })}>
          {open ? say("Show fewer details", "اعرض تفاصيل أقل") : say(`Show more details (${n - OPEN_SECTIONS})`, `اعرض تفاصيل أكتر (${n - OPEN_SECTIONS})`)}
        </button>
      )}
    </main>
  );
}

// Top bar: only the pages this role may open, each with how many items wait in its queue.
// The decision log is not a page of work, so it sits next to "Sign out" instead of in the nav.
export function RoleNav({ pages, page, go, label }) {
  const { S, sees, may, locked } = useOps();
  const { say } = useApp();
  const shown = locked ? [] : pages.filter((p) => p.id !== "log" && (!S || sees(p.id)));
  useEffect(() => { if (S && page !== "log" && !shown.some((p) => p.id === page) && shown.length) go(shown[0].id); });
  useEffect(() => { if (S && page === "log" && !sees("log") && shown.length) go(shown[0].id); });
  const count = !S ? {} : {
    pricing: may("cost") ? S.costs.length : 0,
    customer: S.collection.filter((r) => r.status === "to_do").length,
    treasury: (may("edit:approve") ? S.edits.length : 0) + (may("offinvoice:needs_invoice") ? S.offinvoice.length : 0),
    quality: may("name:same") ? S.names.length : 0,
  };
  return shown.map((p) => (
    <button key={p.id} className={p.id === page ? "on" : ""} onClick={() => go(p.id)}>
      {S && p.id === "exec" ? say("Home", "الرئيسية") : label(p)}
      {count[p.id] > 0 && <i className="nbadge num" title={say("open items", "بنود مفتوحة")}>{fmt(count[p.id])}</i>}
    </button>
  ));
}

export function Account({ page, go }) {
  const { S, actor, logout, sees } = useOps();
  const { say, lang } = useApp();
  if (!S) return null;
  return (
    <div className="acct">
      <span className="acct-who" title={say("Every decision is saved under this role, with the time.", "كل قرار بيتسجّل باسم الدور ده ووقته.")}><span className="live-dot" />{(ROLE_NAMES[actor] || [actor, actor])[lang === "ar" ? 1 : 0]}</span>
      {sees("log") && <button className={page === "log" ? "on" : ""} onClick={() => go("log")}>{say("Log", "السجل")}</button>}
      <button onClick={logout}>{say("Sign out", "خروج")}</button>
    </div>
  );
}

export function OpsStatus({ page }) {
  const { S, err, view, setView, sees } = useOps();
  const { say } = useApp();
  if (!LIVE) return <div className="banner">{say("Read-only copy. To work through the queues, run python app/server.py and open http://127.0.0.1:8765.", "نسخة للقراءة بس. عشان تشتغلي على قوايم الشغل: شغّلي python app/server.py وافتحي http://127.0.0.1:8765.")}</div>;
  if (err) return <div className="banner">{say("The database is not reachable, so the work queues are hidden: ", "الداتابيز مش متاحة، فقوايم الشغل مستخبية: ")}<span className="ltr">{err}</span></div>;
  if (!S || page === "log" || !sees(page, "work") || !sees(page, "analysis")) return null;
  return (
    <div className="ops-status">
      <span className="viewsw" role="tablist">
        <button role="tab" aria-selected={view === "work"} className={view === "work" ? "on" : ""} onClick={() => setView("work")}>{say("To do", "المطلوب")}</button>
        <button role="tab" aria-selected={view === "analysis"} className={view === "analysis" ? "on" : ""} onClick={() => setView("analysis")}>{say("Analysis", "التحليل")}</button>
      </span>
    </div>
  );
}

export function Toast() {
  const { toast } = useOps();
  if (!toast) return null;
  return <div className={`toast${toast.bad ? " bad" : ""}`} role="status">{toast.text}</div>;
}

// ---------- building blocks ----------
function More({ shown, total, onMore, brief }) {
  const { say } = useApp();
  if (brief) return total > shown ? <p className="note">{say(`${total - shown} more on this problem's page.`, `كمان ${total - shown} في صفحة المشكلة.`)}</p> : null;
  if (!total) return <div className="empty">{say("Queue is clear.", "القايمة خلصت.")} 🎉</div>;
  if (total <= shown) return null;
  return <button className="q-more" onClick={onMore}>{say(`Show ${Math.min(8, total - shown)} more (${total - shown} left)`, `اعرض ${Math.min(8, total - shown)} كمان (فاضل ${total - shown})`)}</button>;
}
function useMore(start) { const [n, setN] = useState(start); return [n, () => setN(n + 8)]; }
const Row = ({ children, acts }) => <div className="q-row"><div className="q-main">{children}</div><div className="q-acts">{acts}</div></div>;
function Btn({ children, primary, can, ...p }) { const { busy, may } = useOps(); if (can && !may(can)) return null; return <button className={`q-btn${primary ? " primary" : ""}`} disabled={busy || p.disabled} {...p}>{children}</button>; }

// ---------- progress: the five problems, start -> now ----------
export function Progress() {
  const { S } = useOps();
  const { say } = useApp();
  if (!S) return null;
  const sb = Object.fromEntries(S.scoreboard.map((r) => [r.problem, r]));
  const spec = [
    ["P5", say("Owed by customers", "فلوس عند العملاء"), egp, true],
    ["P2", say("Money with no invoice, unexplained", "فلوس من غير فاتورة مش متفسّرة"), egp, true],
    ["P8", say("Revenue with a known cost", "إيراد تكلفته معروفة"), (v) => `${r1(v)}%`, false],
    ["P3", say("Money edits not reviewed", "تعديلات فلوس مش متراجعة"), fmt, true],
    ["P9", say("Product names to review", "أسماء منتجات للمراجعة"), fmt, true],
  ];
  return (
    <div className="work"><Section title={say("The five problems, from the start to now", "المشاكل الخمسة: من البداية لدلوقتي")}
      sub={say("Every decision in the queues below moves one of these. Collected cash and explained money go down; known cost goes up to the 90% target.", "كل قرار في القوايم تحت بيحرّك رقم من دول. الفلوس اللي اتحصّلت أو اتفسّرت بتنزل، والتكلفة المعروفة بتطلع لهدف 90%.")}>
      <div className="prog">
        {spec.map(([id, label, f, down]) => {
          const r = sb[id]; if (!r) return null; const s = +r.at_start, n = +r.now_value; const moved = n - s;
          const done = down ? (s ? 1 - n / s : 0) : n / 90;
          return (
            <div key={id}>
              <span>{label}</span>
              <b className="num">{f(n)}</b>
              {Math.abs(moved) > 1e-9 && <i className="num">{moved > 0 ? "+" : ""}{f(moved)}</i>}
              <em><s style={{ width: `${Math.max(0, Math.min(1, done)) * 100}%` }} /></em>
              <small>{say("start", "البداية")} {f(s)}{!down && say(" · target 90%", " · الهدف 90%")}</small>
            </div>
          );
        })}
      </div>
    </Section></div>
  );
}

// ---------- P5 collection ----------
const STAGE = { call: ["14+ days: call", "+14 يوم: مكالمة", "crit"], day7: ["2nd reminder", "تذكير تاني", "warn"], day3: ["1st reminder", "تذكير أول", "blue"], new: ["New", "جديدة", ""] };
export function CollectionQueue({ limit = 5, brief }) {
  const { S, decide, may } = useOps();
  const { say } = useApp();
  const [n, more] = useMore(limit);
  const [dates, setDates] = useState({});
  const rows = S.collection.filter((r) => r.status === "to_do");
  return (
    <>
      {rows.slice(0, n).map((r) => {
        const st = STAGE[r.stage]; const d = dates[r.invoice_id] || plus(AS_OF, 3);
        return (
          <Row key={r.invoice_id} acts={<>
            <Btn primary can="collected" onClick={() => decide({ kind: "collected", invoice_id: r.invoice_id }, say(`Invoice ${r.number} closed: ${egp(r.open_balance)} EGP less owed`, `فاتورة ${r.number} اتقفلت: ${egp(r.open_balance)} جنيه نزلوا من اللي عند العملاء`))}>{say("Collected", "اتحصّل")}</Btn>
            {may("promised") && <span className="q-pair"><input type="date" value={d} min={AS_OF} onChange={(e) => setDates({ ...dates, [r.invoice_id]: e.target.value })} aria-label={say("Promise date", "تاريخ الوعد")} />
              <Btn onClick={() => decide({ kind: "promised", invoice_id: r.invoice_id, promised_date: d }, say(`Invoice ${r.number}: promised for ${ddmm(d)}, no reminders until then`, `فاتورة ${r.number}: وعد يوم ${ddmm(d)}، ومفيش تذكير لحد اليوم ده`))}>{say("Promised", "وعد")}</Btn></span>}
            <Btn can="remind" disabled={r.last_action === "remind"} onClick={() => decide({ kind: "remind", invoice_id: r.invoice_id }, say(`Invoice ${r.number}: reminder requested; workflow 1 sends it and marks it sent`, `فاتورة ${r.number}: التذكير اتطلب، وworkflow 1 هيبعته ويعلّم إنه اتبعت`))}>{say("Remind", "تذكير")}</Btn>
          </>}>
            <b className="num">{egp(r.open_balance)}</b> <span className="ar">{r.customer_name || "—"}</span> <span className={`pill ${st[2]}`}>{say(st[0], st[1])}</span>
            {r.reminder_sent_at ? <span className="pill ok">{say("reminder sent", "التذكير اتبعت")}</span> : r.last_action === "remind" ? <span className="pill warn">{say("reminder requested", "تذكير مطلوب")}</span> : null}
            <small>{say("Invoice", "فاتورة")} {r.number} · {r.rep} · {r.age_days} {say("days", "يوم")}</small>
          </Row>
        );
      })}
      <More shown={n} total={rows.length} onMore={more} brief={brief} />
    </>
  );
}

// ---------- P8 cost ----------
export function CostQueue({ limit = 5, brief }) {
  const { S, decide, may } = useOps();
  const { say, t } = useApp();
  const [n, more] = useMore(limit);
  const [fam, setFam] = useState("All");
  const [val, setVal] = useState({});
  const fams = ["All", ...new Set(S.costs.map((r) => r.family))];
  const rows = S.costs.filter((r) => fam === "All" || r.family === fam);
  return (
    <>
      {!brief && <div className="filters q-filter"><label className="fld">{say("Family", "العيلة")}<select value={fam} onChange={(e) => setFam(e.target.value)}>{fams.map((f) => <option key={f} value={f}>{f === "All" ? say("All families", "كل العائلات") : `${t(f)} (${S.costs.filter((r) => r.family === f).length})`}</option>)}</select></label></div>}
      {rows.slice(0, n).map((r) => {
        const v = +(val[r.canonical_name] || 0);
        return (
          <Row key={r.canonical_name} acts={may("cost") && <span className="q-pair">
            <input type="number" min="0" step="1" placeholder={say("unit cost", "تكلفة القطعة")} value={val[r.canonical_name] || ""} onChange={(e) => setVal({ ...val, [r.canonical_name]: e.target.value })} />
            <Btn primary disabled={!(v > 0)} onClick={() => decide({ kind: "cost", canonical_name: r.canonical_name, unit_cost: v },
              (b, a) => say(`Known cost: ${p1(b.coverage.coverage_now)} → ${p1(a.coverage.coverage_now)} of revenue · margin on it ${p1(a.coverage.margin_covered)}`, `الإيراد اللي تكلفته معروفة: ${p1(b.coverage.coverage_now)} ← ${p1(a.coverage.coverage_now)} · الهامش عليه ${p1(a.coverage.margin_covered)}`))}>{say("Save", "سجّل")}</Btn>
          </span>}>
            <b className="num">{egp(r.revenue)}</b> {say("EGP revenue", "جنيه إيراد")} <span className="pill blue">{t(r.family)}</span>
            <small><span className="ar">{r.canonical_name.length > 90 ? r.canonical_name.slice(0, 90) + "…" : r.canonical_name}</span> · {r.lines} {say("lines", "سطر")} · {say("unit price", "سعر القطعة")} {egp(r.median_price)}</small>
          </Row>
        );
      })}
      <More shown={n} total={rows.length} onMore={more} brief={brief} />
    </>
  );
}

// ---------- P3 money edits ----------
const ACT = { treasury_addition_deleted: ["Treasury addition deleted", "مسح إضافة خزنة"], treasury_addition_updated: ["Treasury addition edited", "تعديل إضافة خزنة"], payment_deleted: ["Payment deleted", "مسح دفعة"], payment_updated: ["Payment edited", "تعديل دفعة"], expense_deleted: ["Expense deleted", "مسح مصروف"], expense_updated: ["Expense edited", "تعديل مصروف"], partner_transaction_deleted: ["Partner entry deleted", "مسح حركة شريك"], partner_transaction_updated: ["Partner entry edited", "تعديل حركة شريك"], invoice_deleted: ["Invoice deleted", "مسح فاتورة"], invoice_cancelled: ["Invoice cancelled", "إلغاء فاتورة"] };
export function EditQueue({ limit = 5, removalsOnly, brief }) {
  const { S, decide, may } = useOps();
  const { say } = useApp();
  const [n, more] = useMore(limit);
  const rows = S.edits.filter((r) => !removalsOnly || r.is_removal);
  const D = [["approve", say("Approve", "موافق"), 1], ["reject", say("Reject", "مرفوض")], ["ask", say("Ask why", "استفسار")]];
  return (
    <>
      {rows.slice(0, n).map((r) => {
        const a = ACT[r.action] || [r.action, r.action];
        return (
          <Row key={r.audit_id} acts={D.map(([k, l, p]) => <Btn key={k} can={`edit:${k}`} primary={p} disabled={k === "ask" && r.decision === "ask"} onClick={() => decide({ kind: "edit", audit_id: r.audit_id, decision: k }, say(`Review saved (${l}) · audit ${r.audit_id}`, `المراجعة اتسجّلت (${l}) · audit ${r.audit_id}`))}>{l}</Btn>)}>
            <b className="num">{egp(Math.abs(r.egp))}</b> {say(a[0], a[1])} {r.decision === "ask" && <span className="pill warn">{say("waiting for an answer", "مستني رد")}</span>}
            <small>User {r.user_id} · <span className="ltr">{stamp(r.created_at)}</span> · <span className="ar">{(r.reason || say("no reason written", "من غير سبب مكتوب")).slice(0, 70)}</span></small>
          </Row>
        );
      })}
      <More shown={n} total={rows.length} onMore={more} brief={brief} />
    </>
  );
}

// ---------- P2 money with no invoice ----------
export function OffInvoiceQueue({ limit = 5, brief }) {
  const { S, decide, may } = useOps();
  const { say } = useApp();
  const [n, more] = useMore(limit);
  const [inv, setInv] = useState({});
  const rows = S.offinvoice;
  return (
    <>
      {rows.slice(0, n).map((r) => {
        const id = r.treasury_addition_id, v = +(inv[id] || 0);
        return (
          <Row key={id} acts={<>
            {may("offinvoice:link_invoice") && <span className="q-pair"><input type="number" min="1" step="1" placeholder={say("invoice id", "رقم الفاتورة")} value={inv[id] || ""} onChange={(e) => setInv({ ...inv, [id]: e.target.value })} />
              <Btn disabled={!(v > 0)} onClick={() => decide({ kind: "offinvoice", treasury_addition_id: id, decision: "link_invoice", invoice_id: v }, say(`${egp(r.amount)} EGP linked to invoice ${v}`, `${egp(r.amount)} جنيه اتربطوا بالفاتورة ${v}`))}>{say("Link", "اربط")}</Btn></span>}
            <Btn primary can="offinvoice:needs_invoice" onClick={() => decide({ kind: "offinvoice", treasury_addition_id: id, decision: "needs_invoice" }, say(`${egp(r.amount)} EGP: an order that needs an invoice (workflow 5 drafts it)`, `${egp(r.amount)} جنيه: أوردر محتاج فاتورة (workflow 5 بيعمل الـ draft)`))}>{say("Needs invoice", "محتاج فاتورة")}</Btn>
            <Btn can="offinvoice:not_a_sale" onClick={() => decide({ kind: "offinvoice", treasury_addition_id: id, decision: "not_a_sale" }, say(`${egp(r.amount)} EGP marked "not a sale"`, `${egp(r.amount)} جنيه اتسجّلوا «مش بيع»`))}>{say("Not a sale", "مش بيع")}</Btn>
          </>}>
            <b className="num">{egp(r.amount)}</b> · {ddmm(r.day_local)} · {r.method || ""}
            <small><span className="ar">«{`${r.reason || ""} ${r.notes || ""}`.trim().slice(0, 80)}»</span>
              {r.suggested_invoice_id && say(` · an open invoice has the same amount (id ${r.suggested_invoice_id}): a place to start looking, not proof`, ` · فيه فاتورة مفتوحة بنفس المبلغ (id ${r.suggested_invoice_id}): مكان تبدأ تدوّر فيه، مش دليل`)}</small>
          </Row>
        );
      })}
      <More shown={n} total={rows.length} onMore={more} brief={brief} />
    </>
  );
}

// ---------- P9 product names ----------
export function NameQueue({ limit = 5, brief }) {
  const { S, decide, may } = useOps();
  const { say } = useApp();
  const [n, more] = useMore(limit);
  const rows = S.names;
  return (
    <>
      {rows.slice(0, n).map((r) => (
        <Row key={r.product_name} acts={<>
          <Btn primary can="name:same" onClick={() => decide({ kind: "name", product_name: r.product_name, decision: "same" }, say(`Merged: "${r.product_name}" is now "${r.closest_canonical}" (its cost follows)`, `اتدمجوا: «${r.product_name}» بقى «${r.closest_canonical}» (والتكلفة بتمشي معاه)`))}>{say("Same product", "نفس المنتج")}</Btn>
          <Btn can="name:different" onClick={() => decide({ kind: "name", product_name: r.product_name, decision: "different" }, say("Saved as two different products", "اتسجّل إنهم منتجين مختلفين"))}>{say("Different", "مختلف")}</Btn>
        </>}>
          <span className="ar">«{r.product_name}»</span> ↔ <span className="ar">«{r.closest_canonical}»</span>
          <small>{say("similarity", "تشابه")} {Math.round(100 * r.cosine)}% · {r.n_lines} {say("lines", "سطر")}</small>
        </Row>
      ))}
      <More shown={n} total={rows.length} onMore={more} brief={brief} />
    </>
  );
}

// ---------- page sections (each renders nothing when the page is not live) ----------
export function CollectionWork() {
  const { S } = useOps(); const { say } = useApp();
  if (!S) return null;
  const todo = S.collection.filter((r) => r.status === "to_do");
  const owed = S.scoreboard.find((r) => r.problem === "P5");
  const waiting = S.collection.filter((r) => r.status === "waiting").length, dispute = S.collection.filter((r) => r.status === "dispute").length;
  return (
    <div className="work"><Section fixed tag="computed" title={say(<>To do: <span className="o">{todo.length}</span> invoices need a step. <span className="b">{egp(owed.now_value)} EGP</span> is still with customers.</>, <>المطلوب: <span className="o">{todo.length}</span> فاتورة محتاجة خطوة. لسه <span className="b">{egp(owed.now_value)} جنيه</span> عند العملاء.</>)}
      sub={say(`Oldest and biggest first. Collected closes it here (the payment itself is still entered in the shop's system). Promised pauses reminders until the date. Remind is sent tonight by workflow 1. ${waiting} waiting on a promise · ${dispute} in dispute.`, `الأقدم والأكبر الأول. «اتحصّل» بتقفلها هنا (الدفعة نفسها بتتسجّل في سيستم المحل). «وعد» بيوقف التذكير لحد التاريخ. «تذكير» بيبعته workflow 1 بالليل. ${waiting} مستنيين وعد · ${dispute} عليهم نزاع.`)}>
      <CollectionQueue />
    </Section></div>
  );
}

export function CostWork() {
  const { S } = useOps(); const { say } = useApp();
  if (!S) return null;
  const c = S.coverage;
  return (
    <div className="work"><Section fixed tag="computed" title={say(<>To do: write the missing costs. Known cost is <span className="b">{p1(c.coverage_now)}</span> of revenue now (it started at {p1(c.coverage_start)}).</>, <>المطلوب: اكتب التكلفة الناقصة. الإيراد اللي تكلفته معروفة دلوقتي <span className="b">{p1(c.coverage_now)}</span> (بدأ من {p1(c.coverage_start)}).</>)}
      sub={say(`Sorted by revenue: the top 45 products cover half of the unknown part. One unit cost per product, applied to every line with that name; old invoice prices never change. Margin on the known part: ${p1(c.margin_covered)}.`, `مترتبين بالإيراد: أكبر 45 منتج بيغطّوا نص الجزء المجهول. تكلفة القطعة مرة واحدة لكل منتج، وبتتطبق على كل سطر بنفس الاسم؛ أسعار الفواتير القديمة مابتتغيرش. الهامش على الجزء المعروف: ${p1(c.margin_covered)}.`)}>
      <CostQueue />
    </Section></div>
  );
}

export function TreasuryWork() {
  const { S, may } = useOps(); const { say } = useApp();
  const [pick, setTab] = useState(0);
  if (!S) return null;
  const off = S.scoreboard.find((r) => r.problem === "P2");
  const all = [[0, say(`Money edits (${S.edits.length})`, `تعديلات الفلوس (${S.edits.length})`), may("edit:approve")], [1, say(`No invoice (${S.offinvoice.length})`, `من غير فاتورة (${S.offinvoice.length})`), true]];
  const ok = all.filter((x) => x[2]);
  const tab = ok.some((x) => x[0] === pick) ? pick : ok[0][0];
  const tabs = ok.length > 1 ? ok : [];
  return (
    <div className="work"><Section fixed tag="computed"
      title={tab === 0 ? say(<>To do: <span className="r">{S.edits.length}</span> past money edits and deletes are waiting for the owner's review.</>, <>المطلوب: <span className="r">{S.edits.length}</span> تعديل ومسح فلوس قديم مستنيين مراجعة المالك.</>)
        : say(<>To do: <span className="r">{egp(off.now_value)} EGP</span> came in with no invoice and is still unexplained.</>, <>المطلوب: <span className="r">{egp(off.now_value)} جنيه</span> دخلوا من غير فاتورة ولسه مش متفسّرين.</>)}
      sub={tab === 0 ? say("Workflow 2 now stops new edits before they happen; this closes the old ones. Deletes first.", "workflow 2 بقى بيوقف التعديل الجديد قبل ما يحصل؛ هنا بنقفل القديم. المسح الأول.")
        : say("Link it to an existing invoice, mark it as an order that needs one, or not a sale. A same-amount invoice is only a hint (amount alone matched below chance).", "اربطها بفاتورة موجودة، أو أوردر محتاج فاتورة، أو مش بيع. الفاتورة اللي بنفس المبلغ تلميح بس (المبلغ لوحده طلع أقل من الصدفة).")}>
      {tabs.length > 0 && <div className="presets q-tabs">{tabs.map(([i, l]) => <button key={i} className={`seg${tab === i ? " on" : ""}`} onClick={() => setTab(i)}>{l}</button>)}</div>}
      {tab === 0 ? <EditQueue /> : <OffInvoiceQueue />}
    </Section></div>
  );
}

export function NameWork() {
  const { S } = useOps(); const { say } = useApp();
  if (!S) return null;
  return (
    <div className="work"><Section fixed tag="computed" title={say(<>To do: <span className="o">{S.names.length}</span> product names the model was not sure about.</>, <>المطلوب: <span className="o">{S.names.length}</span> اسم منتج الموديل مكانش متأكد منهم.</>)}
      sub={say("Close in wording but one word differs, so the model never merged them on its own (a wrong merge breaks the numbers). Same product also carries the cost over.", "قريبين في الكتابة بس فيه كلمة مختلفة، فالموديل مادمجهمش لوحده (الدمج الغلط بيبوّظ الأرقام). «نفس المنتج» بتنقل التكلفة كمان.")}>
      <NameQueue />
    </Section></div>
  );
}

// ---------- P11 bag purchase plan (scenario, from the last full weeks) ----------
export function PurchasePlan() {
  const { S } = useOps(); const { say } = useApp();
  if (!S || !S.bags || S.bags.length < 4) return null;
  const w = S.bags, last2 = w.slice(-2), last4 = w.slice(-4);
  const next = (last2[0].bags + last2[1].bags) / 2;
  const boy = last4.reduce((a, r) => a + (r.boy || 0), 0), girl = last4.reduce((a, r) => a + (r.girl || 0), 0);
  const share = boy / (boy + girl || 1), shares = w.map((r) => r.boy / ((r.boy || 0) + (r.girl || 0) || 1));
  const coloured = (boy + girl) / last4.reduce((a, r) => a + r.bags, 0);
  return (
    <div className="work"><Section fixed tag="scenario" title={say(<>To do: buy about <span className="b">{fmt(next)}</span> bags for next week, <span className="b">{Math.round(100 * share)}%</span> baby blue.</>, <>المطلوب: اشتري حوالي <span className="b">{fmt(next)}</span> شنطة للأسبوع الجاي، منهم <span className="b">{Math.round(100 * share)}%</span> لبني.</>)}
      sub={say(`Quantity = average of the last 2 full weeks (the best method in the backtest), range ±35%. Colour split = last 4 weeks. Only ${Math.round(100 * coloured)}% of bag names carry a colour, and the boy share swung from ${Math.round(100 * Math.min(...shares))}% to ${Math.round(100 * Math.max(...shares))}%, so keep 20–30% unprinted and finish it per order.`,
        `الكمية = متوسط آخر أسبوعين كاملين (أحسن طريقة في الـ backtest)، والمدى ±35%. نسبة الألوان من آخر 4 أسابيع. ${Math.round(100 * coloured)}% بس من أسماء الشنط فيها لون، ونسبة الولد اتقلبت بين ${Math.round(100 * Math.min(...shares))}% و${Math.round(100 * Math.max(...shares))}%، فسيب 20–30% من غير طباعة وكمّلها حسب الأوردرات.`)}>
      <div className="wi-grid">
        <div><span>{say("Bags next week", "شنط الأسبوع الجاي")}</span><b className="num">{fmt(next)}</b></div>
        <div><span>{say("Range", "المدى")}</span><b className="num">{fmt(next * 0.65)}–{fmt(next * 1.35)}</b></div>
        <div><span>{say("Baby blue (boy)", "لبني (ولد)")}</span><b className="num">{fmt(next * share)}</b></div>
        <div><span>{say("Rose (girl)", "روز (بنت)")}</span><b className="num">{fmt(next * (1 - share))}</b></div>
      </div>
    </Section></div>
  );
}

export function TodayWork() {
  const { S, may } = useOps(); const { say } = useApp();
  const [pick, setTab] = useState(0);
  if (!S) return null;
  const ok = [[0, say("Call / remind", "كلّم / فكّر"), may("remind") || may("collected")], [1, say("Write costs", "اكتب التكلفة"), may("cost")], [2, say("Review deletes", "راجع المسح"), may("edit:approve")]].filter((x) => x[2]);
  if (!ok.length) return null;
  const tab = ok.some((x) => x[0] === pick) ? pick : ok[0][0];
  return (
    <div className="work"><Section fixed title={say("Today's work: the top three", "شغل النهارده: أهم 3")}
      sub={say("Each button saves a decision and the numbers above move. Full lists are on each page.", "كل زرار بيسجّل قرار والأرقام اللي فوق بتتحرك. القوايم كاملة في صفحة كل مشكلة.")}>
      <div className="presets q-tabs">{ok.map(([i, l]) => <button key={i} className={`seg${tab === i ? " on" : ""}`} onClick={() => setTab(i)}>{l}</button>)}</div>
      {tab === 0 ? <CollectionQueue limit={3} brief /> : tab === 1 ? <CostQueue limit={3} brief /> : <EditQueue limit={3} removalsOnly brief />}
    </Section></div>
  );
}

const DEC = { collected: ["Collected", "اتحصّل"], promised: ["Promised", "وعد"], remind: ["Remind", "تذكير"], dispute: ["Dispute", "نزاع"], reopen: ["Reopened", "اتفتحت"], approve: ["Approved", "موافق"], reject: ["Rejected", "مرفوض"], ask: ["Ask why", "استفسار"], link_invoice: ["Linked to invoice", "اتربطت بفاتورة"], needs_invoice: ["Needs invoice", "محتاج فاتورة"], not_a_sale: ["Not a sale", "مش بيع"], same: ["Same product", "نفس المنتج"], different: ["Different", "مختلف"] };
const AREA = { collection: ["Collection", "تحصيل"], cost: ["Cost", "تكلفة"], edits: ["Money edits", "تعديلات"], offinvoice: ["No invoice", "من غير فاتورة"], names: ["Names", "أسماء"] };
const WHO = ROLE_NAMES;
export function DecisionLog() {
  const { S } = useOps(); const { say, lang } = useApp();
  if (!S) return null;
  const L = (m, k) => (m[k] ? m[k][lang === "ar" ? 1 : 0] : k);
  const rows = S.log.map((r) => ({ when: stamp(r.created_at), who: L(WHO, r.actor), area: L(AREA, r.area), item: r.item, decision: DEC[r.decision] ? L(DEC, r.decision) : r.decision, done: r.done ? `${say("sent", "اتبعت")} ${stamp(r.done)}` : "" }));
  return (
    <div className="work"><Section fixed title={say(<>Decision log: <span className="b">{rows.length}</span> decisions, each with who and when.</>, <>سجل القرارات: <span className="b">{rows.length}</span> قرار، كل واحد باسم اللي أخده ووقته.</>)}
      sub={say("Nothing is deleted: a new decision is a new row, and the latest one per item counts. The Sent column is filled by n8n workflow 1.", "مفيش حاجة بتتمسح: القرار الجديد سطر جديد، والأحدث لكل بند هو اللي بيتحسب. عمود «اتنفّذ» بيملاه workflow 1 في n8n.")}>
      {rows.length ? <Table file="decision_log" rows={rows} cols={[{ k: "When", id: "when" }, { k: "Who", id: "who" }, { k: "Problem", id: "area" }, { k: "Item", id: "item", ar: 1 }, { k: "Decision", id: "decision" }, { k: "Sent", id: "done" }]} />
        : <div className="empty">{say("No decisions yet.", "لسه مفيش قرارات.")}</div>}
    </Section></div>
  );
}
