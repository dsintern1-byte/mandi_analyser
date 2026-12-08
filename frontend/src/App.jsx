import { useEffect, useMemo, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from "recharts";
import { exportUrl, get, useApi } from "./api.js";
import "./styles.css";

const COMMODITIES = ["Wheat", "Bajra", "Maize", "Mustard", "Soybean", "Gram"];
const NAV = [
  ["overview", "Overview", "◫", "Your market at a glance"],
  ["prices", "Price analysis", "⌁", "Historical prices and records"],
  ["commodities", "Commodities", "◈", "Compare all six crops"],
  ["mandis", "Mandi comparison", "▥", "Compare markets and districts"],
  ["districts", "District analysis", "⌖", "Explore Rajasthan districts"],
  ["trends", "Market trends", "↗", "Price movement and indices"],
  ["forecast", "Price forecast", "◔", "Expected prices about a week ahead"],
  ["reports", "Reports", "⇩", "Export market intelligence"],
];
const COLORS = ["#1d754b", "#d19a35", "#4f83c2", "#8d70b5", "#cf735b"];
const money = (v) => v == null || Number.isNaN(Number(v)) ? "—" : `₹${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
const number = (v) => v == null ? "—" : Number(v).toLocaleString("en-IN");
const dateFmt = (v) => v ? new Date(`${v}T00:00:00`).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "—";
const dateTimeFmt = (v) => v ? new Date(v).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "—";
const pct = (v) => v == null ? "—" : `${Number(v) > 0 ? "+" : ""}${Number(v).toFixed(1)}%`;
const clean = (v) => v == null || v === "" ? "—" : v;

// API responses may be a direct array or an object wrapping the array.
// Keep the UI safe when the backend returns an unexpected response shape.
function asArray(value, keys = ["items", "rows", "commodities", "data", "results"]) {
  if (Array.isArray(value)) return value;
  if (!value || typeof value !== "object") return [];
  for (const key of keys) {
    if (Array.isArray(value[key])) return value[key];
  }
  return [];
}

function useLoad(path, params = {}, deps = []) {
  const [state, setState] = useState({ data: null, error: "", loading: true });
  const key = JSON.stringify(params);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const ctrl = new AbortController();
    setState((s) => ({ ...s, loading: true, error: "" }));
    get(path, params, ctrl.signal).then((data) => setState({ data, error: "", loading: false }))
      .catch((e) => { if (e.name !== "AbortError") setState((s) => ({ ...s, error: e.message, loading: false })); });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, key, tick, ...deps]);
  return { ...state, reload: () => setTick((n) => n + 1) };
}

function Icon({ children }) { return <span className="nav-icon" aria-hidden="true">{children}</span>; }
function SectionTitle({ eyebrow, title, detail, action }) {
  return <div className="section-title"><div><div className="eyebrow">{eyebrow}</div><h2>{title}</h2>{detail && <p>{detail}</p>}</div>{action}</div>;
}
function Panel({ title, subtitle, action, children, className = "" }) {
  return <section className={`panel ${className}`}><div className="panel-head"><div><h3>{title}</h3>{subtitle && <p>{subtitle}</p>}</div>{action}</div>{children}</section>;
}
function StateMessage({ error, loading, empty, onRetry }) {
  if (loading) return <div className="state-message"><span className="spinner"/> Loading historical price data…</div>;
  if (error) return <div className="state-message error-state"><strong>Could not load this data</strong><span>{error}</span>{onRetry && <button className="button button-soft" onClick={onRetry}>Try again</button>}</div>;
  if (empty) return <div className="state-message">{empty}</div>;
  return null;
}
// Small status badge used by the Commodities page and MSP table.
// Defined locally so the page never references an undeclared component.
function StatusPill({ status }) {
  const label = status == null || status === "" ? "Unknown" : String(status);
  const normalized = label.toLowerCase();
  const tone = normalized.includes("available") || normalized.includes("above")
    ? { background: "#e8f4ec", color: "#176b45" }
    : normalized.includes("below") || normalized.includes("unavailable") || normalized.includes("no data")
      ? { background: "#f1f2f3", color: "#68727a" }
      : { background: "#fff5df", color: "#8a641b" };
  return <span className="status-pill" style={{ display: "inline-flex", alignItems: "center", borderRadius: 999, padding: "4px 9px", fontSize: 12, fontWeight: 600, lineHeight: 1.3, whiteSpace: "nowrap", ...tone }}>{label}</span>;
}
function Metric({ label, value, hint, tone = "green", icon = "◈" }) {
  return <div className="metric-card"><div className="metric-top"><span>{label}</span><span className={`metric-icon ${tone}`}>{icon}</span></div><div className="metric-value">{value}</div>{hint && <div className="metric-hint">{hint}</div>}</div>;
}
function ChartTooltip({ active, payload, label, isDate = true }) {
  if (!active || !payload?.length) return null;
  return <div className="chart-tooltip"><strong>{isDate ? dateFmt(label) : label}</strong>{payload.map((p) => <div key={p.dataKey} style={{ color: p.color || p.fill }}>{p.name}: {money(p.value)}</div>)}</div>;
}
function FilterBar({ filters, setFilters, options, onReset }) {
  const update = (k, v) => setFilters((f) => ({ ...f, [k]: v }));
  const markets = options.data?.markets || [];
  return <div className="filterbar">
    <label><span>Commodity</span><select value={filters.commodity} onChange={(e) => update("commodity", e.target.value)}><option value="">All commodities</option>{COMMODITIES.map((c) => <option key={c}>{c}</option>)}</select></label>
    <label><span>District</span><select value={filters.district} onChange={(e) => update("district", e.target.value)}><option value="">All districts</option>{(options.data?.districts || []).map((d) => <option key={d}>{d}</option>)}</select></label>
    <label className="market-filter"><span>Mandi</span><select value={filters.market} onChange={(e) => update("market", e.target.value)}><option value="">All mandis</option>{markets.map((m) => <option key={`${m.market}-${m.district}`} value={m.market}>{m.market}{m.district ? ` · ${m.district}` : ""}</option>)}</select></label>
    <label><span>From date</span><input type="date" value={filters.date_from} min={options.data?.date_range?.min || undefined} max={options.data?.date_range?.max || undefined} onChange={(e) => update("date_from", e.target.value)}/></label>
    <label><span>To date</span><input type="date" value={filters.date_to} min={filters.date_from || options.data?.date_range?.min || undefined} max={options.data?.date_range?.max || undefined} onChange={(e) => update("date_to", e.target.value)}/></label>
    <button className="button button-reset" onClick={onReset}>↺ Reset</button>
  </div>;
}
function PriceTable({ filters, refreshKey, compact = false }) {
  const [page, setPage] = useState(1); const [sortBy, setSortBy] = useState("date"); const [order, setOrder] = useState("desc");
  const data = useLoad("/api/prices", { ...filters, page, page_size: compact ? 8 : 25, sort_by: sortBy, order }, [refreshKey]);
  const sort = (key) => { if (key === sortBy) setOrder((v) => v === "asc" ? "desc" : "asc"); else { setSortBy(key); setOrder("desc"); } setPage(1); };
  const cols = [["date", "Date"], ["district", "District"], ["market", "Mandi"], ["commodity", "Commodity"], ["min_price", "Min price"], ["max_price", "Max price"], ["modal_price", "Modal price"]];
  return <Panel title="Latest mandi price records" subtitle={data.data ? `${number(data.data.total)} records match the selected filters` : "Verified market-level price records"} action={!compact && <a className="text-link" href={exportUrl(filters)} download>Download CSV ↗</a>}>
    <StateMessage loading={data.loading && !data.data} error={data.error} onRetry={data.reload}/>
    {data.data && <><div className="table-scroll"><table><thead><tr>{cols.map(([key, label]) => <th key={key} onClick={() => sort(key)} className="sortable">{label}{sortBy === key ? (order === "asc" ? " ↑" : " ↓") : ""}</th>)}</tr></thead><tbody>{data.data.items.map((r) => <tr key={r.id}><td>{dateFmt(r.date)}</td><td>{r.district}</td><td className="strong-cell">{r.market}</td><td><span className="commodity-tag">{r.commodity}</span></td><td className="numeric">{money(r.min_price)}</td><td className="numeric">{money(r.max_price)}</td><td className="numeric emphasis">{money(r.modal_price)}</td></tr>)}</tbody></table></div>{!data.data.items.length && <div className="state-message">No records found for these filters.</div>}{!compact && data.data.pages > 1 && <div className="pagination"><span>Page {data.data.page} of {data.data.pages}</span><div><button disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>← Previous</button><button disabled={page >= data.data.pages} onClick={() => setPage((p) => p + 1)}>Next →</button></div></div>}</>}
  </Panel>;
}
function Overview({ filters, refreshKey, go }) {
  const k = useLoad("/api/kpis", filters, [refreshKey]);
  const comparison = useLoad("/api/compare/commodities", filters, [refreshKey]);
  const trend = useLoad("/api/compare/trends", filters, [refreshKey]);
  const current = filters.commodity ? k.data?.commodities?.[filters.commodity] : null;
  const summary = current?.summary || {};
  const rows = comparison.data?.rows || [];
  const chartRows = useMemo(() => {
    const dates = trend.data?.dates || [];
    return dates.map((date) => { const row = { date }; (trend.data?.series || []).forEach((s) => { const p = s.points.find((x) => x.date === date); row[s.commodity] = p?.avg_modal ?? null; }); return row; });
  }, [trend.data]);
  return <>
    <SectionTitle eyebrow="MARKET OVERVIEW" title="Good morning, market watcher" detail="A live view of agricultural prices and market activity across Rajasthan." action={<span className="live-indicator"><i/> Market intelligence</span>}/>
    <div className="metric-grid">
      <Metric label="Average modal price" value={current?.has_data ? money(summary.avg_modal) : "—"} hint={current?.latest_date ? `Latest · ${dateFmt(current.latest_date)}` : "Select a commodity to view its average"} icon="₹"/>
      <Metric label="Mandis reporting" value={current?.has_data ? number(summary.markets_reporting) : number(rows.reduce((n, r) => n + (r.markets_reporting || 0), 0))} hint="Reporting in selected scope" tone="gold" icon="⌖"/>
      <Metric label="Price records" value={current?.has_data ? number(summary.records) : number(rows.reduce((n, r) => n + (r.records || 0), 0))} hint="Latest available reporting date" tone="blue" icon="▤"/>
      <Metric label="Price range" value={current?.has_data ? `${money(summary.min_price)} – ${money(summary.max_price)}` : "—"} hint="Minimum to maximum price / quintal" tone="purple" icon="↕"/>
    </div>
    {k.error && <div className="inline-error">KPI data: {k.error}</div>}
    <div className="content-grid overview-grid">
      <Panel title="Commodity price movement" subtitle="Daily average modal price · ₹ per quintal" action={<button className="text-link-button" onClick={() => go("trends")}>View trends ↗</button>}>
        <StateMessage loading={trend.loading && !trend.data} error={trend.error} onRetry={trend.reload}/>
        {chartRows.length > 0 && <div className="chart-area"><ResponsiveContainer width="100%" height="100%"><LineChart data={chartRows} margin={{ top: 10, right: 12, left: 0, bottom: 0 }}><CartesianGrid strokeDasharray="3 5" vertical={false}/><XAxis dataKey="date" tickFormatter={(v) => new Date(`${v}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" })} tickLine={false} axisLine={false}/><YAxis tickFormatter={(v) => `₹${v}`} width={64} tickLine={false} axisLine={false}/><Tooltip content={<ChartTooltip/>}/><Legend iconType="circle"/><Line dataKey="Wheat" stroke={COLORS[0]} strokeWidth={2.6} dot={false} connectNulls/><Line dataKey="Mustard" stroke={COLORS[1]} strokeWidth={2.4} dot={false} connectNulls/><Line dataKey="Bajra" stroke={COLORS[2]} strokeWidth={2.4} dot={false} connectNulls/><Line dataKey="Soybean" stroke={COLORS[3]} strokeWidth={2.4} dot={false} connectNulls/><Line dataKey="Gram" stroke={COLORS[4]} strokeWidth={2.4} dot={false} connectNulls/></LineChart></ResponsiveContainer></div>}
      </Panel>
      <Panel title="Commodity snapshot" subtitle="Latest available market position" action={<button className="text-link-button" onClick={() => go("commodities")}>Full analysis ↗</button>}>
        <StateMessage loading={comparison.loading && !comparison.data} error={comparison.error} onRetry={comparison.reload}/>
        <div className="commodity-list">{rows.map((r, i) => <div className="commodity-row" key={r.commodity}><span className="commodity-dot" style={{ background: COLORS[i] }}/><div className="commodity-name"><strong>{r.label || r.commodity}</strong><small>{r.has_data ? `${number(r.markets_reporting)} mandis · ${dateFmt(r.date)}` : "No data available"}</small></div><div className="commodity-price">{r.has_data ? money(r.avg_modal) : "—"}<small className={r.change_vs_previous?.pct > 0 ? "positive" : r.change_vs_previous?.pct < 0 ? "negative" : "muted-text"}>{r.change_vs_previous?.pct == null ? "" : pct(r.change_vs_previous.pct)}</small></div></div>)}</div>
      </Panel>
    </div>
    <PriceTable filters={filters} refreshKey={refreshKey} compact/>
  </>;
}
function PriceAnalysis({ filters, refreshKey }) {
  const trend = useLoad("/api/trends", { ...filters, group_by: "none", top: 5 }, [refreshKey]);
  const series = trend.data?.series?.[0]?.points || [];
  const rows = series.map((p) => ({ ...p, average: p.avg_modal }));
  return <><SectionTitle eyebrow="PRICE INTELLIGENCE" title="Price analysis" detail="Explore historical modal, minimum and maximum prices for your selected commodity."/><Panel title={`${filters.commodity || "Selected commodity"} · historical prices`} subtitle="Daily market price trend in ₹ per quintal"><StateMessage loading={trend.loading && !trend.data} error={trend.error} onRetry={trend.reload}/>{rows.length > 0 && <div className="chart-area chart-large"><ResponsiveContainer width="100%" height="100%"><LineChart data={rows}><CartesianGrid strokeDasharray="3 5" vertical={false}/><XAxis dataKey="date" tickFormatter={(v) => new Date(`${v}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" })} tickLine={false} axisLine={false}/><YAxis tickFormatter={(v) => `₹${v}`} width={68} tickLine={false} axisLine={false}/><Tooltip content={<ChartTooltip/>}/><Legend/><Line dataKey="average" name="Average modal" stroke="#176b45" strokeWidth={3} dot={false}/><Line dataKey="min_price" name="Minimum" stroke="#d19a35" strokeDasharray="5 5" dot={false}/><Line dataKey="max_price" name="Maximum" stroke="#6386b6" strokeDasharray="5 5" dot={false}/></LineChart></ResponsiveContainer></div>}</Panel><PriceTable filters={filters} refreshKey={refreshKey}/></>;
}
function Commodities({ filters, refreshKey }) {
  const data = useLoad("/api/compare/commodities", filters, [refreshKey]); const availability = useLoad("/api/commodities", filters, [refreshKey]);
  const rows = asArray(data.data, ["rows", "items"]);
  const availabilityRows = asArray(availability.data, ["commodities", "items", "rows", "data", "results"]);
  return <><SectionTitle eyebrow="CROP INTELLIGENCE" title="Commodity analysis" detail="Compare all six supported crops using the latest available mandi data."/>
    <StateMessage loading={availability.loading && !availability.data} error={availability.error} onRetry={availability.reload} empty={!availability.loading && !availability.error && availabilityRows.length === 0 ? "Commodity availability data is empty or has an unexpected response format." : null}/>
    {availabilityRows.length > 0 && <div className="commodity-cards">{availabilityRows.map((c, i) => <div className="commodity-card" key={c.name || c.commodity || i}><div className="commodity-card-top"><span className="commodity-dot" style={{ background: COLORS[i % COLORS.length] }}/><span>{c.season || "Market season"}</span></div><h3>{c.label || c.name || c.commodity || "Commodity"}</h3><div className="commodity-card-price">{c.has_data ? money(rows.find((r) => r.commodity === (c.name || c.commodity))?.avg_modal) : "No data"}</div><div className="commodity-card-meta">{number(c.markets)} mandis · {number(c.records)} records</div><div className="commodity-card-footer"><span>Latest: {dateFmt(c.latest_date)}</span><StatusPill status={c.has_data ? "Available" : "No data"}/></div></div>)}</div>}
    <Panel title="Side-by-side commodity comparison" subtitle="Average modal price on each commodity's latest available date"><StateMessage loading={data.loading && !data.data} error={data.error} onRetry={data.reload}/>{rows.length > 0 && <div className="chart-area"><ResponsiveContainer width="100%" height="100%"><BarChart data={rows.filter((r) => r.has_data)} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}><CartesianGrid strokeDasharray="3 5" vertical={false}/><XAxis dataKey="label" tickLine={false} axisLine={false}/><YAxis tickFormatter={(v) => `₹${v}`} tickLine={false} axisLine={false}/><Tooltip content={<ChartTooltip isDate={false}/>}/><Bar dataKey="avg_modal" name="Average modal price" radius={[7,7,0,0]}>{rows.map((r, i) => <Cell key={r.commodity} fill={COLORS[i % COLORS.length]}/>)}</Bar></BarChart></ResponsiveContainer></div>}</Panel><Panel title="MSP position" subtitle="Mandi modal price compared with the applicable government support price"><div className="table-scroll"><table><thead><tr><th>Commodity</th><th>Modal price</th><th>MSP</th><th>Difference</th><th>Markets below MSP</th><th>Position</th></tr></thead><tbody>{rows.map((r) => <tr key={r.commodity}><td className="strong-cell">{r.label}</td><td className="numeric">{money(r.avg_modal)}</td><td className="numeric">{money(r.msp?.msp)}</td><td className="numeric">{r.msp?.gap == null ? "—" : money(r.msp.gap)}</td><td>{r.msp?.markets_below_msp == null ? "—" : `${r.msp.markets_below_msp} / ${r.msp.markets_total}`}</td><td><StatusPill status={r.msp?.status || (r.has_data ? "MSP unavailable" : "No data")}/></td></tr>)}</tbody></table></div></Panel></>;
}
function MandiComparison({ filters, refreshKey }) {
  const [level, setLevel] = useState("market"); const data = useLoad("/api/markets/compare", { ...filters, level, limit: 40 }, [refreshKey]); const rows = data.data?.rows || [];
  return <><SectionTitle eyebrow="MARKET BENCHMARKS" title="Mandi comparison" detail="Find stronger and weaker mandi prices for the selected commodity."/><Panel title="Compare by market or district" subtitle={data.data?.date ? `Reporting date · ${dateFmt(data.data.date)} · Average ${money(data.data.average_modal)}` : "Latest available reporting date"} action={<div className="segmented"><button className={level === "market" ? "selected" : ""} onClick={() => setLevel("market")}>Mandis</button><button className={level === "district" ? "selected" : ""} onClick={() => setLevel("district")}>Districts</button></div>}><StateMessage loading={data.loading && !data.data} error={data.error} onRetry={data.reload}/>{rows.length > 0 && <div className="chart-area chart-large"><ResponsiveContainer width="100%" height="100%"><BarChart data={rows.slice(0, 18)} layout="vertical" margin={{ top: 6, right: 35, left: 15, bottom: 0 }}><CartesianGrid strokeDasharray="3 5" horizontal={false}/><XAxis type="number" tickFormatter={(v) => `₹${v}`} tickLine={false} axisLine={false}/><YAxis type="category" dataKey={level === "market" ? "market" : "district"} width={135} tickLine={false} axisLine={false}/><Tooltip content={<ChartTooltip isDate={false}/>}/><Bar dataKey="avg_modal" name="Average modal price" fill="#176b45" radius={[0,6,6,0]}/></BarChart></ResponsiveContainer></div>}</Panel><Panel title="Market ranking" subtitle={`${rows.length} ${level === "market" ? "mandis" : "districts"} in the selected comparison`}><div className="table-scroll"><table><thead><tr><th>Rank</th><th>{level === "market" ? "Mandi" : "District"}</th>{level === "market" && <th>District</th>}<th>Average modal</th><th>Min</th><th>Max</th><th>vs. average</th><th>Records</th></tr></thead><tbody>{rows.map((r, i) => <tr key={`${r.market || r.district}-${i}`}><td><span className="rank-chip">{i + 1}</span></td><td className="strong-cell">{r.market || r.district}</td>{level === "market" && <td>{r.district}</td>}<td className="numeric emphasis">{money(r.avg_modal)}</td><td className="numeric">{money(r.min_price)}</td><td className="numeric">{money(r.max_price)}</td><td><span className={r.diff_vs_avg_pct >= 0 ? "positive" : "negative"}>{pct(r.diff_vs_avg_pct)}</span></td><td>{number(r.records)}</td></tr>)}</tbody></table></div></Panel></>;
}
function Districts({ filters, refreshKey }) {
  const data = useLoad("/api/districts/analysis", { ...filters, limit: 100 }, [refreshKey]); const matrix = useLoad("/api/districts/matrix", { ...filters, commodity: "" }, [refreshKey]); const rows = data.data?.rows || [];
  const max = Math.max(1, ...rows.map((r) => Number(r.avg_modal || 0)));
  return <><SectionTitle eyebrow="REGIONAL INTELLIGENCE" title="District analysis" detail="Understand how agricultural prices vary across Rajasthan districts."/><div className="metric-grid three"><Metric label="Districts reporting" value={number(rows.length)} hint={data.data?.date ? `As of ${dateFmt(data.data.date)}` : "Latest available date"} icon="⌖"/><Metric label="State average modal" value={money(data.data?.state_average_modal)} hint="Selected commodity" tone="gold" icon="₹"/><Metric label="Applicable MSP" value={money(data.data?.msp?.msp)} hint={data.data?.msp?.season || "MSP reference"} tone="blue" icon="▤"/></div><Panel title="District price leaderboard" subtitle="Sorted by average modal price · relative bar indicates price level"><StateMessage loading={data.loading && !data.data} error={data.error} onRetry={data.reload}/><div className="district-list">{rows.map((r, i) => <div className="district-row" key={r.district}><span className="district-rank">{String(i + 1).padStart(2, "0")}</span><div className="district-main"><div className="district-label"><strong>{r.district}</strong><span>{number(r.markets)} mandis · {number(r.records)} records</span></div><div className="bar-track"><div className="bar-fill" style={{ width: `${Math.max(2, Number(r.avg_modal || 0) / max * 100)}%` }}/></div></div><div className="district-price">{money(r.avg_modal)}<small className={r.vs_state_avg_pct >= 0 ? "positive" : "negative"}>{pct(r.vs_state_avg_pct)} vs state</small></div></div>)}</div></Panel><Panel title="District × commodity coverage" subtitle="Latest available modal price per district and crop; dates may differ by district"><StateMessage loading={matrix.loading && !matrix.data} error={matrix.error} onRetry={matrix.reload}/>{matrix.data && <div className="table-scroll"><table><thead><tr><th>District</th>{(matrix.data.commodities || []).map((c) => <th key={c.name}>{c.label || c.name}</th>)}</tr></thead><tbody>{(matrix.data.rows || []).map((r) => <tr key={r.district}><td className="strong-cell">{r.district}</td>{(matrix.data.commodities || []).map((c) => { const v = r.values?.[c.name]; return <td key={c.name} className="numeric">{v ? <><strong>{money(v.avg_modal)}</strong><small className="cell-date">{dateFmt(v.date)}</small></> : "—"}</td>; })}</tr>)}</tbody></table></div>}</Panel></>;
}
function Trends({ filters, refreshKey }) {
  const data = useLoad("/api/compare/trends", filters, [refreshKey]); const [mode, setMode] = useState("price"); const [period, setPeriod] = useState("daily");
  const dates = data.data?.dates || [];
  const dailyRows = dates.map((date) => { const r = { date }; (data.data?.series || []).forEach((s) => { const p = s.points.find((x) => x.date === date); r[s.commodity] = mode === "index" ? p?.index : p?.avg_modal; }); return r; });
  const rows = period === "daily" ? dailyRows : (() => { const buckets = {}; dailyRows.forEach(r => { const d = new Date(`${r.date}T00:00:00`); const day = (d.getDay()+6)%7; d.setDate(d.getDate()-day); const key=d.toISOString().slice(0,10); buckets[key] ||= {date:key, _n:{}}; COMMODITIES.forEach(c=>{ if(r[c]!=null){buckets[key][c]=(buckets[key][c]||0)+Number(r[c]); buckets[key]._n[c]=(buckets[key]._n[c]||0)+1;}});}); return Object.values(buckets).sort((a,b)=>a.date.localeCompare(b.date)).map(r=>{COMMODITIES.forEach(c=>{if(r._n[c])r[c]=Number((r[c]/r._n[c]).toFixed(2));}); delete r._n; return r;}); })();
  return <><SectionTitle eyebrow="MARKET MOVEMENT" title="Market trends" detail="Compare daily prices or weekly averages across commodities."/><Panel title={`${period === "daily" ? "Daily" : "Weekly"}-multi-commodity trend`} subtitle={mode === "price" ? "Average modal price · ₹ per quintal" : "Indexed performance · first available date = 100"} action={<div className="segmented"><button className={period === "daily" ? "selected" : ""} onClick={() => setPeriod("daily")}>Daily</button><button className={period === "weekly" ? "selected" : ""} onClick={() => setPeriod("weekly")}>Weekly</button><button className={mode === "index" ? "selected" : ""} onClick={() => setMode("index")}>Index 100</button><button className={mode === "price" ? "selected" : ""} onClick={() => setMode("price")}>Price</button></div>}><StateMessage loading={data.loading && !data.data} error={data.error} onRetry={data.reload}/>{rows.length > 0 && <div className="chart-area chart-large"><ResponsiveContainer width="100%" height="100%"><LineChart data={rows}><CartesianGrid strokeDasharray="3 5" vertical={false}/><XAxis dataKey="date" tickFormatter={(v) => new Date(`${v}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" })} tickLine={false} axisLine={false}/><YAxis tickFormatter={(v) => mode === "price" ? `₹${v}` : v} tickLine={false} axisLine={false}/><Tooltip content={<ChartTooltip/>}/><Legend iconType="circle"/>{COMMODITIES.map((c, i) => <Line key={c} dataKey={c} name={c} stroke={COLORS[i]} strokeWidth={2.5} dot={false} connectNulls/> )}</LineChart></ResponsiveContainer></div>}<p className="panel-note">{period === "weekly" ? "Weekly values are arithmetic averages of the available daily observations within each week; missing days are not imputed." : (data.data?.note || "Each commodity is displayed using its own historical reporting dates.")}</p></Panel></>;
}

function Forecast({ filters, refreshKey }) {
  // Forecast publication is independent of the historical data filter: only crops passing the
  // walk-forward publication rule appear as forecasts; withheld crops remain visible as unavailable.
  const [crop, setCrop] = useState("");
  const data = useLoad("/api/forecast", { district: filters.district, market: filters.market }, [refreshKey]);
  const d = data.data; const crops = d?.crops || [];
  const rows = (d?.rows || []).filter((r) => !crop || r.commodity === crop);
  const summary = (d?.summary || []).filter((s) => !crop || s.commodity === crop);
  const notPublished = crops.filter((c) => !c.published && (!crop || c.commodity === crop));
  const chartRows = rows.slice(0, 20).map((r) => ({ name: r.market, last: r.last_price, predicted: r.predicted_price }));
  const evidenceFor = (c) => d?.evidence?.[c];
  const why = (c) => {
    const ev = evidenceFor(c.commodity) || c;
    if (!ev.months_counted) return "No usable walk-forward evidence is available yet; this crop is not approved for publication.";
    const interval = ev.confidence_low_pct != null && ev.confidence_high_pct != null
      ? ` Its 95% improvement interval is ${pct(ev.confidence_low_pct)} to ${pct(ev.confidence_high_pct)}.` : "";
    if (ev.verdict === "WORSE") return `The model performed worse than the no-change baseline.${interval}`;
    if (ev.confidence_low_pct != null && ev.confidence_high_pct != null && ev.confidence_low_pct <= 0 && ev.confidence_high_pct >= 0)
      return `The measured improvement (${pct(ev.improvement_pct)}) is uncertain because the 95% interval includes zero.${interval}`;
    if ((ev.months_beaten ?? 0) / ev.months_counted < 0.6)
      return `It beat the no-change baseline in ${ev.months_beaten} of ${ev.months_counted} test months, below the required 60% of months.${interval}`;
    return `It has not met every publication condition, so its result is not considered proven.${interval}`;
  };
  return <><SectionTitle eyebrow="LOOKING AHEAD" title="Price forecast" detail="Historical-data-based modal price estimates for each mandi, compared with its last reported price. Each forecast date is shown explicitly."
      action={d?.available && crops.length > 0 ? <label className="inline-select"><span>Crop</span><select value={crop} onChange={(e) => setCrop(e.target.value)}><option value="">All crops</option>{crops.map((c) => <option key={c.commodity} value={c.commodity}>{c.commodity}{c.published ? "" : " (no forecast)"}</option>)}</select></label> : null}/>
    <StateMessage loading={data.loading && !data.data} error={data.error} onRetry={data.reload}/>
    {d && !d.available && <div className="state-message">{d.reason}</div>}
    {d?.available && <>
      <div className="metric-grid four">
        <Metric label="Published mandi forecasts" value={number(rows.length)} hint={d.forecast_dates?.length ? `Target dates ${dateFmt(d.forecast_dates[0])}${d.forecast_dates.length > 1 ? ` – ${dateFmt(d.forecast_dates[d.forecast_dates.length - 1])}` : ""}` : "No target dates available"} icon="◔"/>
        <Metric label="Crops with a forecast" value={number(summary.length)} hint={summary.map((s) => s.commodity).join(", ") || "None for this selection"} tone="gold" icon="◈"/>
        <Metric label="Crops without a forecast" value={number(notPublished.length)} hint={notPublished.map((c) => c.commodity).join(", ") || "All shown crops are published"} tone="blue" icon="⚑"/>
        <Metric label="Walk-forward MAE" value={d.performance?.mae_model != null ? money(d.performance.mae_model) : "—"} hint={d.performance?.mae_baseline != null ? `No-change baseline ${money(d.performance.mae_baseline)} · ₹/qtl` : "Evaluation unavailable"}/>
      </div>
      <Panel title="Forecast coverage & timing" subtitle={`Generated ${dateTimeFmt(d.generated_at)} · Historical source: data.gov.in · Prices in ₹ per quintal`}>
        <div className="table-scroll"><table><thead><tr><th>Crop</th><th>Mandis forecast</th><th>Latest input date</th><th>Forecast date(s)</th><th>Horizon</th></tr></thead><tbody>
          {summary.map((s) => <tr key={s.commodity}><td className="strong-cell">{s.commodity}</td><td>{number(s.markets)}</td><td>{dateFmt(s.latest_input_date)}</td><td>{s.forecast_date_start ? `${dateFmt(s.forecast_date_start)}${s.forecast_date_end && s.forecast_date_end !== s.forecast_date_start ? ` – ${dateFmt(s.forecast_date_end)}` : ""}` : "—"}</td><td>{s.horizon_days_min != null ? (s.horizon_days_min === s.horizon_days_max ? `${s.horizon_days_min} days` : `${s.horizon_days_min}–${s.horizon_days_max} days`) : "—"}</td></tr>)}
        </tbody></table></div>
        <p className="panel-note">Forecast dates are calculated separately for each mandi from its last available report. The horizon can differ when mandis have different reporting dates.</p>
      </Panel>
      {d.performance && <Panel title="Model performance (walk-forward evaluation)" subtitle={`${number(d.performance.n)} evaluated market forecasts across ${number(d.performance.weeks)} test weeks · evaluation data through ${dateFmt(d.performance.evaluation_data_last_day)}`}>
        <div className="metric-grid three">
          <Metric label="MAE improvement vs no-change" value={pct(d.performance.improvement_pct)} hint={d.performance.verdict || "No verdict available"} tone={d.performance.improvement_pct > 0 ? "green" : "blue"}/>
          <Metric label="Direction accuracy" value={pct(d.performance.direction_accuracy_pct)} hint="Among market observations that moved" tone="blue"/>
          <Metric label="Prediction range coverage" value={pct(d.performance.range_coverage_pct)} hint="Observed coverage of the model's published range" tone="gold"/>
        </div>
        <p className="panel-note">Overall evaluation is not a guarantee of future accuracy. A crop is published only when its own walk-forward evidence meets the project's publication rule. Evaluation results can change after retraining.</p>
      </Panel>}
      {notPublished.length > 0 && <Panel title="No reliable forecast" subtitle="Published only when a crop beats “price stays the same” in the walk-forward test">
        <div className="table-scroll"><table className="wrap-table"><thead><tr><th>Crop</th><th>What the test found</th><th>What to assume</th></tr></thead><tbody>{notPublished.map((c) => <tr key={c.commodity}><td className="strong-cell">{c.commodity}</td><td>{why(c)}</td><td>No forecast is shown. The best estimate is that the price stays close to its latest reported price.</td></tr>)}</tbody></table></div>
      </Panel>}
      {summary.length > 0 && <Panel title="Forecast by crop" subtitle="Average of published mandi-level estimates · ₹ per quintal; this is not a guaranteed market average">
        <div className="table-scroll"><table><thead><tr><th>Commodity</th><th>Mandis</th><th>Avg last price</th><th>Avg forecast</th><th>Median change</th><th>Rising / falling</th><th>Backtest result</th></tr></thead><tbody>{summary.map((s) => { const ev = evidenceFor(s.commodity); return <tr key={s.commodity}><td className="strong-cell">{s.commodity}</td><td>{number(s.markets)}</td><td className="numeric">{money(s.avg_last_price)}</td><td className="numeric emphasis">{money(s.avg_predicted_price)}</td><td><span className={s.median_change_pct > 0 ? "positive" : s.median_change_pct < 0 ? "negative" : "muted-text"}>{pct(s.median_change_pct)}</span></td><td>{s.rising} / {s.falling}</td><td>{ev?.verdict || (ev?.months_counted ? `Beat no-change in ${ev.months_beaten}/${ev.months_counted} months` : "Evidence unavailable")}</td></tr>; })}</tbody></table></div>
      </Panel>}
      {crops.length > 0 && <Panel title="Model evidence by crop" subtitle="All six crops · walk-forward backtest compared with the no-change baseline; positive improvement means lower model error">
        <div className="table-scroll"><table><thead><tr><th>Crop</th><th>Test observations</th><th>Model MAE</th><th>Baseline MAE</th><th>Improvement</th><th>95% interval</th><th>Months beaten</th><th>Publication</th></tr></thead><tbody>{crops.map((c) => { const ev = evidenceFor(c.commodity) || c; return <tr key={c.commodity}><td className="strong-cell">{c.commodity}</td><td>{number(ev?.n)}</td><td className="numeric">{money(ev?.mae_model)}</td><td className="numeric">{money(ev?.mae_baseline)}</td><td><span className={ev?.improvement_pct > 0 ? "positive" : ev?.improvement_pct < 0 ? "negative" : "muted-text"}>{pct(ev?.improvement_pct)}</span></td><td>{ev?.confidence_low_pct != null && ev?.confidence_high_pct != null ? `${pct(ev.confidence_low_pct)} to ${pct(ev.confidence_high_pct)}` : "—"}</td><td>{ev?.months_counted ? `${ev.months_beaten}/${ev.months_counted}` : "—"}</td><td>{c.published ? "Published" : "Withheld"}</td></tr>; })}</tbody></table></div>
        <p className="panel-note">A confidence interval that crosses 0% means the model's improvement over the baseline is not statistically clear. Withheld crops remain withheld; this table explains the evidence for all six crops.</p>
      </Panel>}
      {chartRows.length > 0 && <Panel title="Last price vs forecast" subtitle={rows.length > 20 ? "First 20 mandis of the selection" : "Selected mandis"}>
        <div className="chart-area chart-large"><ResponsiveContainer width="100%" height="100%"><BarChart data={chartRows} margin={{ top: 8, right: 12, left: 0, bottom: 40 }}><CartesianGrid strokeDasharray="3 5" vertical={false}/><XAxis dataKey="name" interval={0} angle={-30} textAnchor="end" height={70} tickLine={false} axisLine={false}/><YAxis tickFormatter={(v) => `₹${v}`} width={64} tickLine={false} axisLine={false}/><Tooltip content={<ChartTooltip isDate={false}/>}/><Legend/><Bar dataKey="last" name="Last price" fill="#9aa9a0" radius={[4,4,0,0]}/><Bar dataKey="predicted" name="Forecast" fill="#1d754b" radius={[4,4,0,0]}/></BarChart></ResponsiveContainer></div>
      </Panel>}
      {(summary.length > 0 || notPublished.length === 0) && <Panel title="Mandi forecasts" subtitle={`${number(rows.length)} published forecasts${d.withheld_count ? ` · ${number(d.withheld_count)} withheld as unreliable` : ""}`}>
        {!rows.length && <div className="state-message">No published forecast for this selection. Try another crop or clear the district/mandi filter.</div>}
        {rows.length > 0 && <div className="table-scroll"><table><thead><tr><th>Mandi</th><th>District</th><th>Crop</th><th>Last report</th><th>Last price</th><th>Forecast for</th><th>Horizon</th><th>Forecast</th><th>Change</th><th>80% range</th></tr></thead><tbody>{rows.map((r) => <tr key={`${r.commodity}-${r.district}-${r.market}`}><td className="strong-cell">{r.market}</td><td>{r.district}</td><td><span className="commodity-tag">{r.commodity}</span></td><td>{dateFmt(r.last_report_date)}</td><td className="numeric">{money(r.last_price)}</td><td>{dateFmt(r.forecast_for_date)}</td><td>{r.forecast_horizon_days != null ? `${r.forecast_horizon_days} days` : "—"}</td><td className="numeric emphasis">{money(r.predicted_price)}</td><td><span className={r.expected_change_pct > 0 ? "positive" : r.expected_change_pct < 0 ? "negative" : "muted-text"}>{pct(r.expected_change_pct)}</span></td><td className="numeric">{r.range_low_80 != null && r.range_high_80 != null ? `${money(r.range_low_80)} – ${money(r.range_high_80)}` : "—"}</td></tr>)}</tbody></table></div>}
        <p className="panel-note">{d.note}</p>
      </Panel>}
      {d.job && <p className={`panel-note ${d.job.status === "failed" ? "negative" : ""}`}>{d.job.status === "failed"
        ? `The last automatic ${d.job.job} update failed at "${d.job.failed_step}" on ${dateTimeFmt(d.job.finished_at)}; these forecasts may be out of date.`
        : `Last automatic ${d.job.job} update: ${dateTimeFmt(d.job.finished_at)}.`}</p>}
    </>}
  </>;
}

function Reports({ filters }) {
  const weekly = useLoad("/api/weekly/summary", filters, []);
  const pdfUrl = exportUrl(filters).replace("/api/export/csv", "/api/weekly/report.pdf");
  const kinds = [["commodity_summary", "Commodity summary", "A latest-price snapshot across all supported crops."], ["district_analysis", "District analysis", "District-wise price and market coverage."], ["msp", "MSP comparison", "Modal prices compared with applicable MSP."], ["history", "Price history", "Historical price records for the selected filters."]];
  const rows = weekly.data?.rows || [];
  const chartRows = rows.filter((r) => r.comparison_available);
  return <><SectionTitle eyebrow="DATA EXPORTS" title="Reports & downloads" detail="Generate downloadable reports and weekly market intelligence."/>
    <Panel title="Weekly market intelligence" subtitle={`Current: ${weekly.data?.period_start || "—"} to ${weekly.data?.period_end || "—"} · Previous: ${weekly.data?.previous_start || "—"} to ${weekly.data?.previous_end || "—"}`} action={<a className="button button-primary" href={pdfUrl} download="MandiLens_weekly_report.pdf">Download Weekly Report PDF ↓</a>}>
      <StateMessage loading={weekly.loading && !weekly.data} error={weekly.error} onRetry={weekly.reload}/>
      {weekly.data && <>
        <div className="metric-grid four">
          <Metric label="Records this week" value={number(weekly.data.coverage?.records)} hint={`${number(weekly.data.coverage?.districts)} districts · ${number(weekly.data.coverage?.markets)} mandis`}/>
          <Metric label="Rising commodities" value={number(weekly.data.rising_commodities?.length || 0)} hint={(weekly.data.rising_commodities || []).join(", ") || "None identified"}/>
          <Metric label="Falling commodities" value={number(weekly.data.falling_commodities?.length || 0)} hint={(weekly.data.falling_commodities || []).join(", ") || "None identified"}/>
          <Metric label="Stable commodities" value={number(weekly.data.stable_commodities?.length || 0)} hint={(weekly.data.stable_commodities || []).map(r => r.commodity).join(", ") || "None identified"}/>
        </div>
        <div className="table-scroll" style={{marginTop:16}}><table><thead><tr><th>Commodity</th><th>Previous Week Avg</th><th>Current Week Avg</th><th>Change (₹/Qtl)</th><th>Change (%)</th><th>Trend</th></tr></thead><tbody>{rows.map(r=><tr key={r.commodity}><td className="strong-cell">{r.commodity}</td><td>{money(r.previous_average)}</td><td>{money(r.weekly_average)}</td><td>{r.change_rupees == null ? "Insufficient Data" : `${r.change_rupees > 0 ? "+" : ""}${money(r.change_rupees)}`}</td><td>{r.change_pct == null ? "Insufficient Data" : pct(r.change_pct)}</td><td>{({increased:"Rising",decreased:"Falling",stable:"Stable",insufficient_comparison_data:"Insufficient Data"})[r.direction] || "Insufficient Data"}</td></tr>)}</tbody></table></div>
        {chartRows.length > 0 && <div className="chart-grid" style={{marginTop:18}}>
          <Panel title="Previous vs current week" subtitle="Average modal price · ₹ per quintal"><div className="chart-area"><ResponsiveContainer width="100%" height="100%"><BarChart data={chartRows} margin={{top:8,right:12,left:4,bottom:4}}><CartesianGrid strokeDasharray="3 5" vertical={false}/><XAxis dataKey="commodity"/><YAxis/><Tooltip formatter={(v)=>money(v)}/><Legend/><Bar dataKey="previous_average" name="Previous week" fill="#9aa9a0" radius={[4,4,0,0]}/><Bar dataKey="weekly_average" name="Current week" fill="#1d754b" radius={[4,4,0,0]}/></BarChart></ResponsiveContainer></div></Panel>
          <Panel title="Commodity-wise weekly movement" subtitle="Percentage change from previous week"><div className="chart-area"><ResponsiveContainer width="100%" height="100%"><BarChart data={chartRows} margin={{top:8,right:12,left:4,bottom:4}}><CartesianGrid strokeDasharray="3 5" vertical={false}/><XAxis dataKey="commodity"/><YAxis tickFormatter={(v)=>`${v}%`}/><Tooltip formatter={(v)=>v == null ? "Insufficient Data" : `${Number(v).toFixed(2)}%`}/><Bar dataKey="change_pct" name="Change (%)" radius={[4,4,0,0]}>{chartRows.map((r)=> <Cell key={r.commodity} fill={r.change_pct >= 0 ? "#1d754b" : "#c45a4d"}/>)}</Bar></BarChart></ResponsiveContainer></div></Panel>
        </div>}
        <div className="metric-grid four" style={{marginTop:16}}>{[["Biggest increase (₹)",weekly.data.largest_increase,"change_rupees"],["Biggest decrease (₹)",weekly.data.largest_decrease,"change_rupees"],["Biggest increase (%)",weekly.data.most_increased_pct,"change_pct"],["Biggest decrease (%)",weekly.data.most_decreased_pct,"change_pct"]].map(([label,r,field])=><Metric key={label} label={label} value={r?.commodity || "—"} hint={r?.[field] != null ? `${r[field] > 0 ? "+" : ""}${field === "change_pct" ? `${Number(r[field]).toFixed(2)}%` : money(r[field])}` : "No comparable data"}/>)}</div>
        {weekly.data.summary_points?.length>0 && <div style={{marginTop:12}}><strong>Verified observations from stored prices</strong><ul>{weekly.data.summary_points.map((p,i)=><li key={i}>{p.text}</li>)}</ul></div>}
        <p className="panel-note">{weekly.data.note}</p>
        <p className="panel-note">Possible factors only: arrivals and supply, demand, seasonal/harvest conditions, weather, MSP procurement, and transport. The stored price data does not verify these as causes.</p>
        <p className="panel-note">Coverage: {number(weekly.data.coverage?.records)} records across {number(weekly.data.coverage?.districts)} districts and {number(weekly.data.coverage?.markets)} mandis.</p>
      </>}
    </Panel>
    <div className="report-grid"><div className="report-card"><div className="report-icon">⇩</div><h3>Historical analysis & forecast PDF</h3><p>Filtered price trend, available published forecasts, prediction ranges and limitations.</p><a className="button button-primary" href={`${exportUrl(filters).replace("/api/export/csv", "/api/forecast/report.pdf")}`} download>Download PDF <span>↗</span></a></div>{kinds.map(([kind, title, desc]) => <div className="report-card" key={kind}><div className="report-icon">⇩</div><h3>{title}</h3><p>{desc}</p><a className="button button-primary" href={`${exportUrl(filters).replace("/api/export/csv", "/api/export/report")}${exportUrl(filters).includes("?") ? "&" : "?"}kind=${kind}`} download>Download CSV <span>↗</span></a></div>)}</div><Panel title="Custom filtered price export" subtitle="Export all price rows matching the active filters"><div className="export-summary"><div><strong>Current selection</strong><p>{filters.commodity || "All commodities"} · {filters.district || "All districts"} · {filters.market || "All mandis"}</p><small>{filters.date_from || "Any start date"} to {filters.date_to || "Latest available"}</small></div><a className="button button-primary" href={exportUrl(filters)} download>Export price records ↓</a></div></Panel></>;
}

export default function App() {
  const [page, setPage] = useState("overview");
  const [filters, setFilters] = useState({ commodity: "Wheat", district: "", market: "", date_from: "", date_to: "" });
  const [refreshKey, setRefreshKey] = useState(0);
  const options = useLoad("/api/filters", { commodity: filters.commodity, district: filters.district }, [refreshKey]);
  const freshness = useApi("/api/freshness", {}, [refreshKey]);
  const active = NAV.find((n) => n[0] === page) || NAV[0];
  const go = (p) => { setPage(p); window.scrollTo({ top: 0, behavior: "smooth" }); };
  useEffect(() => { if (filters.district && options.data?.districts && !options.data.districts.includes(filters.district)) setFilters((f) => ({ ...f, district: "", market: "" })); }, [options.data]);
  const pageContent = {
    overview: <Overview filters={filters} refreshKey={refreshKey} go={go}/>,
    prices: <PriceAnalysis filters={filters} refreshKey={refreshKey}/>,
    commodities: <Commodities filters={filters} refreshKey={refreshKey}/>,
    mandis: <MandiComparison filters={filters} refreshKey={refreshKey}/>,
    districts: <Districts filters={filters} refreshKey={refreshKey}/>,
    trends: <Trends filters={filters} refreshKey={refreshKey}/>,
    forecast: <Forecast filters={filters} refreshKey={refreshKey}/>,
    reports: <Reports filters={filters}/>,
  };
  return <div className="app-shell">
    <aside className="sidebar"><div className="brand"><div className="brand-mark">🌾</div><div><strong>Mandi<span>Lens</span></strong><small>RAJASTHAN AGRI INTELLIGENCE</small></div></div><div className="workspace-label">WORKSPACE</div><nav>{NAV.map(([id, label, icon, hint]) => <button key={id} className={`nav-item ${page === id ? "active" : ""}`} onClick={() => go(id)}><Icon>{icon}</Icon><span>{label}</span>{page === id && <i/>}</button>)}</nav><div className="sidebar-bottom"><div className="sidebar-status"><span className="status-orb"/><div><strong>Historical price data</strong><small>{freshness.data?.latest_price_date ? `Prices stored up to ${dateFmt(freshness.data.latest_price_date)}` : freshness.data ? "No price data stored yet" : "Loading…"}</small></div></div><div className="sidebar-foot">RAJASTHAN · INDIA<br/>AGRICULTURAL MARKET INTELLIGENCE</div></div></aside>
    <main className="main-area"><header className="topbar"><div className="breadcrumb"><span>Workspace</span><b>/</b><strong>{active[1]}</strong></div><div className="top-actions"><span className="top-date">{new Date().toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric" })}</span><button className="icon-button" title="Reload this view" onClick={() => { freshness.reload(); setRefreshKey((v) => v + 1); }}>↻</button></div></header>
      <div className="page-content"><div className="global-filter-wrap"><div className="filter-heading"><div><strong>Market filters</strong><span>Refine the data shown across your dashboard</span></div><span className="filter-scope">GLOBAL FILTERS</span></div><FilterBar filters={filters} setFilters={setFilters} options={options} onReset={() => setFilters({ commodity: "Wheat", district: "", market: "", date_from: "", date_to: "" })}/></div>
      {pageContent[page]}
      <footer className="app-footer"><span>© {new Date().getFullYear()} MandiLens · Rajasthan Mandi Price Analysis</span><span>Prices in ₹ per quintal · Historical Agmarknet price records</span></footer></div>
    </main>
  </div>;
}
