import { createContext, useContext, useMemo, useState } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

// ---------- formatting (Western digits in both languages, like the shop's own invoices) ----------
export const fmt = (v) => Math.round(v).toLocaleString("en-US");
export const egp = (v) => (v == null ? "–" : (v < 0 ? "−" : "") + fmt(Math.abs(v)));
export const pct = (v) => (v == null || Number.isNaN(v) || !Number.isFinite(v) ? "–" : `${Math.round(v * 100)}%`);
export const compact = (v) => (Math.abs(v) >= 1e6 ? `${(v / 1e6).toFixed(2)}M` : Math.abs(v) >= 1e3 ? `${Math.round(v / 1e3)}K` : fmt(v));
// brand palette, validated on the #201a27 panel (dataviz validator): baby blue + rose, ordinal blue ramp for aging
// light story theme; blue/rose validated on white (dataviz validator), ordinal blue ramp for age buckets
export const C = { s1: "#3f7fd0", s2: "#c9517f", seq: ["#2b5fa3", "#9fc0ea", "#5f95da", "#3f7fd0"], grid: "#f1edef", axis: "#e2dbdf", none: "#e4dde1", soft: "#9fc0ea" };

// ---------- language + filters, shared by every page ----------
export const Ctx = createContext(null);
export const useApp = () => useContext(Ctx);

export const Tag = ({ t: tag }) => { const { t } = useApp(); return <span className={`tag ${tag}`}>{t(tag)}</span>; };

export function Kpis({ items }) {
  const { t, L, active } = useApp();
  return (
    <div className="kpis">
      {items.map((k, i) => (
        <div className="kpi" key={i}>
          <div className="kpi-tags"><Tag t={k.tag} />{k.fixed && active && <span className="chip mini">{t("All data")}</span>}</div>
          <div className="kpi-label">{L(k, "label")}</div>
          <div className="kpi-value">{k.raw ?? (k.value == null ? "–" : k.int ? fmt(k.value) : egp(k.value))}{!k.int && !k.raw && k.value != null && <small>{t("EGP")}</small>}</div>
          <div className="kpi-note">{L(k, "note")}</div>
          {k.viz && <div className="kpi-viz">{k.viz}</div>}
        </div>
      ))}
    </div>
  );
}

// Section = one story block: a sentence (with the number in it), a short line under it, then one visual.
export function Section({ title, sub, tag, fixed, children, extra }) {
  const { t, active } = useApp();
  return (
    <section className="sec">
      <div className="sec-head">
        <h2>{title}</h2>
        <div className="sec-tags">{extra}{fixed && active && <span className="chip-all">{t("All data")}</span>}{tag && <Tag t={tag} />}</div>
      </div>
      {sub && <p className="sub">{sub}</p>}
      {children}
    </section>
  );
}

// fixed = this panel ignores the filters; says so only while a filter is on
export function Panel({ span = 6, title, sub, tag, fill, fixed, children, extra }) {
  const { t, active } = useApp();
  return (
    <section className={`panel s${span}${fill ? " fill" : ""}`}>
      <div className="panel-head">
        <div><h3>{t(title)}</h3>{sub && <p>{typeof sub === "string" ? t(sub) : sub}</p>}</div>
        <div className="head-tags">{extra}{fixed && active && <span className="chip mini">{t("All data")}</span>}{tag && <Tag t={tag} />}</div>
      </div>
      <div className="panel-body">{children}</div>
    </section>
  );
}

export function Bars({ rows, label, value, text, extra, color = C.s1, lw = 120, ar = false, title, onPick, picked }) {
  const max = Math.max(...rows.map(value), 0) || 1;
  if (!rows.length) return <Empty />;
  return (
    <div className="bars" style={{ "--lw": `${lw}px` }}>
      {rows.map((r, i) => {
        const key = label(r);
        const Row = onPick ? "button" : "div";
        return (
          <Row className={`bar-row${onPick ? " pick" : ""}${picked && picked === r ? " on" : ""}`} key={i} title={title ? title(r) : undefined} onClick={onPick ? () => onPick(r) : undefined}>
            <span className={`lab${ar ? " ar" : ""}`}>{key}</span>
            <span className="track"><span className="fill" style={{ width: `${(100 * Math.max(value(r), 0)) / max}%`, background: typeof color === "function" ? color(r, i) : color }} /></span>
            <span className="val">{text ? text(r) : egp(value(r))}{extra && <span>{extra(r)}</span>}</span>
          </Row>
        );
      })}
    </div>
  );
}

export const Empty = () => { const { t } = useApp(); return <div className="empty small">{t("No data for this filter.")}</div>; };

// Table: click a header to sort, search box, CSV download. Rows with _cls (totals) stay pinned at the bottom.
export function Table({ cols, rows, collapsed, file = "table", plain }) {
  const { t } = useApp();
  const [q, setQ] = useState("");
  const [sort, setSort] = useState(null);
  const body = rows.filter((r) => !r._cls), pinned = rows.filter((r) => r._cls);
  const cell = (c, r) => (c.tr ? t(r[c.id]) : r[c.id]);
  const shown = useMemo(() => {
    let out = body;
    if (q.trim()) {
      const s = q.trim().toLowerCase();
      out = out.filter((r) => cols.some((c) => String(cell(c, r) ?? "").toLowerCase().includes(s)));
    }
    if (sort) {
      const c = cols.find((x) => x.id === sort.id);
      out = [...out].sort((a, b) => {
        const x = a[sort.id], y = b[sort.id];
        if (x == null) return 1; if (y == null) return -1;
        const r = c.num ? x - y : String(cell(c, a)).localeCompare(String(cell(c, b)), "ar");
        return sort.dir * r;
      });
    }
    return out;
  }, [body, q, sort, t]);
  const csv = () => {
    const esc = (v) => (v == null ? "" : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
    const lines = [cols.map((c) => esc(t(c.k))).join(","), ...[...shown, ...pinned].map((r) => cols.map((c) => esc(cell(c, r))).join(","))];
    const url = URL.createObjectURL(new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `amira_${file}.csv` });
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  // click cycle per column: default direction (numbers high→low, text A→Z) → reversed → off
  const click = (c) => !plain && setSort((s) => {
    const def = c.num ? -1 : 1;
    if (s?.id !== c.id) return { id: c.id, dir: def };
    return s.dir === def ? { id: c.id, dir: -def } : null;
  });
  const table = (
    <>
      {!plain && (
        <div className="tbl-tools">
          {body.length > 6 && <input className="tbl-search" placeholder={t("Search")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("Search")} />}
          <span className="tbl-count">{shown.length} {t("rows")}</span>
          <button className="tbl-btn" onClick={csv} title={t("Download CSV")}>
            <svg viewBox="0 0 24 24"><path d="M12 3v12M7 10l5 5 5-5M5 21h14" /></svg>CSV
          </button>
        </div>
      )}
      <div className="tbl-wrap">
        <table>
          <thead><tr>{cols.map((c) => (
            <th key={c.id} className={`${c.num ? "rn" : ""}${plain ? "" : " sortable"}`} onClick={() => click(c)} aria-sort={sort?.id === c.id ? (sort.dir === 1 ? "ascending" : "descending") : undefined}>
              {t(c.k)}{sort?.id === c.id && <i className="arrow">{sort.dir === 1 ? "▲" : "▼"}</i>}
            </th>))}</tr></thead>
          <tbody>
            {[...shown, ...pinned].map((r, i) => (
              <tr key={i} className={r._cls || ""}>
                {cols.map((c) => <td key={c.id} className={`${c.num ? "rn" : ""}${c.ar ? " ar" : ""}`}>{c.f ? c.f(r[c.id], r) : cell(c, r)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!shown.length && <Empty />}
    </>
  );
  return collapsed ? <details><summary>{t(collapsed)}</summary>{table}</details> : table;
}

export function Alerts({ items }) {
  const { t, L } = useApp();
  return (
    <div className="todo">
      {items.map((a, i) => (
        <div className={a.level} key={i}>
          <span className="lvl">{t(a.level)}</span><b>{L(a, "title")}</b><p>{L(a, "body")}</p>
        </div>
      ))}
    </div>
  );
}

export function ChartTip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="tt"><b>{label}</b>
      {payload.filter((p) => typeof p.value === "number").map((p) => <div key={p.name}><span><i style={{ background: p.color }} />{p.name}</span><span className="num">{egp(p.value)}</span></div>)}
    </div>
  );
}

export function Legend({ items }) {
  const { t } = useApp();
  return <div className="legend">{items.map(([k, c]) => <span key={k}><i style={{ background: c }} />{t(k)}</span>)}</div>;
}

export function Spark({ data, k, color }) {
  return (
    <div className="ltr">
      <ResponsiveContainer width="100%" height={38}>
        <AreaChart data={data} margin={{ top: 3, right: 0, left: 0, bottom: 0 }}>
          <Area dataKey={k} type="monotone" stroke={color} strokeWidth={1.6} fill={color} fillOpacity={0.12} dot={false} isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export function Split({ parts }) {
  const { t } = useApp();
  const tot = parts.reduce((a, p) => a + Math.max(p.v, 0), 0) || 1;
  return (
    <>
      <div className="split">{parts.map((p) => <span key={p.k} style={{ width: `${(100 * Math.max(p.v, 0)) / tot}%`, background: p.c }} title={`${t(p.k)}: ${egp(p.v)}`} />)}</div>
      <div className="split-key">{parts.map((p) => <span key={p.k}><i style={{ background: p.c }} />{t(p.k)} {pct(p.v / tot)}</span>)}</div>
    </>
  );
}

export function Weekly({ data, a, b, height = 280, labels }) {
  const { t } = useApp();
  if (!data.length) return <Empty />;
  return (
    <>
      <Legend items={b.key ? [[a.name, C.s1], [b.name, C.s2]] : [[a.name, C.s1]]} />
      <div className="chart-box ltr" style={{ minHeight: height }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} barGap={3} barCategoryGap="22%" margin={{ top: labels ? 20 : 6, right: 4, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke={C.grid} />
            <XAxis dataKey="label" tickLine={false} axisLine={{ stroke: C.axis }} />
            <YAxis tickFormatter={compact} tickLine={false} axisLine={false} width={44} />
            <Tooltip content={<ChartTip />} cursor={{ fill: "rgba(0,0,0,0.03)" }} />
            <Bar dataKey={a.key} name={t(a.name)} fill={C.s1} radius={[5, 5, 0, 0]} maxBarSize={40} isAnimationActive={false}>
              {labels && <LabelList dataKey={a.key} position="top" formatter={compact} className="bar-lab" />}
            </Bar>
            {b.key && <Bar dataKey={b.key} name={t(b.name)} fill={C.s2} radius={[5, 5, 0, 0]} maxBarSize={40} isAnimationActive={false} />}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}

export function BarsV({ data }) {
  const { t } = useApp();
  const rows = data.map((d) => ({ ...d, bucket: t(d.bucket) }));
  return (
    <div className="ltr">
      <ResponsiveContainer width="100%" height={210}>
        <BarChart data={rows} margin={{ top: 20, right: 4, left: 0, bottom: 0 }} barCategoryGap="24%">
          <CartesianGrid vertical={false} stroke={C.grid} />
          <XAxis dataKey="bucket" tickLine={false} axisLine={{ stroke: C.axis }} />
          <YAxis tickLine={false} axisLine={false} width={32} allowDecimals={false} />
          <Tooltip cursor={{ fill: "rgba(0,0,0,0.03)" }} content={({ active, payload, label }) => active && payload?.length ? <div className="tt"><b>{label}</b>{payload[0].value} {t("invoices")}</div> : null} />
          <Bar dataKey="n" fill={C.s1} radius={[4, 4, 0, 0]} maxBarSize={56} isAnimationActive={false}>
            <LabelList dataKey="n" position="top" className="bar-lab" />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
