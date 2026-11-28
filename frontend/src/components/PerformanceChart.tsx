import { useEffect, useId, useMemo, useState } from "react";
import { getJson } from "../api/client";
import type { ChartRange, MarketHistoryView, PortfolioHistoryView } from "../api/types";
import { Select } from "./Select";

export const RANGES: ChartRange[] = ["1D", "1W", "1M", "3M", "6M", "1Y", "5Y"];
const INDEXES = [["SPY", "S&P 500"], ["QQQ", "Nasdaq 100"], ["DIA", "Dow"], ["IWM", "Russell 2000"]] as const;
const W = 1100, H = 340, L = 56, R = 18, T = 16, B = 28;

interface Pt { t: number; p: number } // time (ms) and % change from the first point

/** Each value as a % change from the first one, so a portfolio and an index share one scale. */
export function normalize(points: { t: string; v: number | string }[]): Pt[] {
  const pts = points.map((x) => ({ t: Date.parse(x.t), v: Number(x.v) })).filter((x) => Number.isFinite(x.t) && Number.isFinite(x.v) && x.v > 0);
  if (pts.length === 0) return [];
  const base = pts[0].v;
  return pts.map((x) => ({ t: x.t, p: (x.v / base - 1) * 100 }));
}

const fmtPct = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(2)}%`;
const fmtDate = (t: number, range: ChartRange) =>
  new Date(t).toLocaleString("en-US", range === "1D" ? { hour: "numeric", minute: "2-digit" } : range === "5Y" ? { month: "short", year: "numeric" } : { month: "short", day: "numeric" });

/** A smooth path through the points that never overshoots them (monotone cubic). */
function smoothPath(p: [number, number][]): string {
  const n = p.length;
  if (n < 2) return "";
  const dx = p.slice(1).map((q, i) => q[0] - p[i][0]);
  const m = p.slice(1).map((q, i) => (dx[i] ? (q[1] - p[i][1]) / dx[i] : 0));
  const t = new Array<number>(n);
  t[0] = m[0]; t[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2;
  for (let i = 0; i < n - 1; i++) {
    if (m[i] === 0) { t[i] = 0; t[i + 1] = 0; continue; }
    const a = t[i] / m[i], b = t[i + 1] / m[i], h = Math.hypot(a, b);
    if (h > 3) { t[i] = (3 * a / h) * m[i]; t[i + 1] = (3 * b / h) * m[i]; }
  }
  let d = `M${p[0][0].toFixed(1)},${p[0][1].toFixed(1)}`;
  for (let i = 0; i < n - 1; i++) {
    const w = dx[i] / 3;
    d += ` C${(p[i][0] + w).toFixed(1)},${(p[i][1] + t[i] * w).toFixed(1)} ${(p[i + 1][0] - w).toFixed(1)},${(p[i + 1][1] - t[i + 1] * w).toFixed(1)} ${p[i + 1][0].toFixed(1)},${p[i + 1][1].toFixed(1)}`;
  }
  return d;
}

function Series({ pts, x, y, cls, base, fill }: { pts: Pt[]; x: (t: number) => number; y: (p: number) => number; cls: string; base?: number; fill?: string }) {
  if (pts.length === 0) return null;
  if (pts.length === 1) return <circle className={cls} cx={x(pts[0].t)} cy={y(pts[0].p)} r="3.5" />;
  const xy = pts.map((q): [number, number] => [x(q.t), y(q.p)]);
  const line = smoothPath(xy);
  return (
    <>
      {fill && base !== undefined && <path d={`${line} L${xy[xy.length - 1][0].toFixed(1)},${base} L${xy[0][0].toFixed(1)},${base} Z`} fill={fill} stroke="none" />}
      <path className={cls} d={line} fill="none" />
    </>
  );
}

/** Portfolio and an index fund on one chart, both as % change over the chosen range. */
export function PerformanceChart() {
  const [range, setRange] = useState<ChartRange>("1M");
  const [index, setIndex] = useState<string>("SPY");
  const [market, setMarket] = useState<Pt[] | null>(null);
  const [folio, setFolio] = useState<{ pts: Pt[]; since: string | null } | null>(null);
  const [hover, setHover] = useState<number | null>(null);
  const gid = useId().replace(/:/g, "");

  useEffect(() => {
    let live = true;
    setMarket(null);
    const load = () => getJson<MarketHistoryView>(`/api/history/market?symbol=${index}&range=${range}`).then((v) => live && setMarket(normalize(v.points)), () => live && setMarket([]));
    load();
    const t = range === "1D" ? setInterval(load, 60_000) : undefined;
    return () => { live = false; if (t) clearInterval(t); };
  }, [index, range]);
  useEffect(() => {
    let live = true;
    setFolio(null);
    const load = () => getJson<PortfolioHistoryView>(`/api/history/portfolio?range=${range}`).then((v) => live && setFolio({ pts: normalize(v.points), since: v.since }), () => live && setFolio({ pts: [], since: null }));
    load();
    const t = range === "1D" ? setInterval(load, 60_000) : undefined;
    return () => { live = false; if (t) clearInterval(t); };
  }, [range]);

  const geo = useMemo(() => {
    const all = [...(market ?? []), ...(folio?.pts ?? [])];
    if (all.length === 0) return null;
    const t0 = Math.min(...all.map((q) => q.t)), t1 = Math.max(...all.map((q) => q.t));
    let lo = Math.min(0, ...all.map((q) => q.p)), hi = Math.max(0, ...all.map((q) => q.p));
    const pad = (hi - lo) * 0.08 || 0.5;
    lo -= pad; hi += pad;
    const x = (t: number) => L + ((t - t0) / (t1 - t0 || 1)) * (W - L - R);
    const y = (p: number) => T + (1 - (p - lo) / (hi - lo)) * (H - T - B);
    return { t0, t1, lo, hi, x, y };
  }, [market, folio]);

  const name = INDEXES.find(([s]) => s === index)?.[1] ?? index;
  const near = (pts: Pt[] | undefined, t: number) => (pts && pts.length ? pts.reduce((a, b) => (Math.abs(b.t - t) < Math.abs(a.t - t) ? b : a)) : null);
  const hoverT = geo && hover !== null ? geo.t0 + ((hover - L) / (W - L - R)) * (geo.t1 - geo.t0) : null;
  const mEnd = market && market.length ? market[market.length - 1].p : null;
  const fEnd = folio && folio.pts.length > 1 ? folio.pts[folio.pts.length - 1].p : null;
  const shortHistory = folio && folio.pts.length > 0 && market && market.length > 0 && folio.pts[0].t - market[0].t > (geo ? (geo.t1 - geo.t0) * 0.05 : 0);

  return (
    <section className="card perf" aria-label="Performance">
      <div className="row">
        <h2 className="h">Performance</h2>
        <div className="perf-controls">
          <Select label="Compare with" options={INDEXES.map(([, n]) => n)} value={name} onPick={(n) => setIndex(INDEXES.find(([, x]) => x === n)?.[0] ?? "SPY")} />
          <div className="pills" role="group" aria-label="Time range">
            {RANGES.map((r) => <button key={r} type="button" className="pill-btn" aria-pressed={range === r} onClick={() => setRange(r)}>{r}</button>)}
          </div>
        </div>
      </div>
      <div className="perf-tiles">
        <div className="perf-tile folio"><span className="lbl">Your portfolio</span><b className={fEnd === null ? "" : fEnd >= 0 ? "up" : "down"}>{fEnd !== null ? fmtPct(fEnd) : "—"}</b></div>
        <div className="perf-tile idx"><span className="lbl">{name}</span><b className={mEnd === null ? "" : mEnd >= 0 ? "up" : "down"}>{mEnd !== null ? fmtPct(mEnd) : "—"}</b></div>
        <div className="perf-tile"><span className="lbl">Against {name}</span>{fEnd !== null && mEnd !== null ? <b className={fEnd - mEnd >= 0 ? "up" : "down"}>{fEnd - mEnd >= 0 ? "Ahead " : "Behind "}{Math.abs(fEnd - mEnd).toFixed(2)} pts</b> : <b>—</b>}</div>
      </div>
      {!geo ? (
        <p className="lbl perf-empty">{market === null || folio === null ? "Loading…" : "No history to show for this range yet."}</p>
      ) : (
        <svg className="perf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Percent change over ${range}: your portfolio compared with ${name}`}
          onMouseMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); setHover(((e.clientX - r.left) / r.width) * W); }} onMouseLeave={() => setHover(null)}>
          <defs>
            <linearGradient id={`${gid}-f`} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--accent)" stopOpacity="0.32" /><stop offset="100%" stopColor="var(--accent)" stopOpacity="0" /></linearGradient>
          </defs>
          {[0, 1, 2, 3].map((i) => {
            const v = geo.hi - ((geo.hi - geo.lo) * i) / 3;
            return <g key={i}><line className="perf-grid" x1={L} x2={W - R} y1={geo.y(v)} y2={geo.y(v)} /><text className="perf-tick" x={L - 8} y={geo.y(v) + 4} textAnchor="end">{fmtPct(v)}</text></g>;
          })}
          <line className="perf-zero" x1={L} x2={W - R} y1={geo.y(0)} y2={geo.y(0)} />
          <text className="perf-tick" x={L} y={H - 6}>{fmtDate(geo.t0, range)}</text>
          <text className="perf-tick" x={W - R} y={H - 6} textAnchor="end">{fmtDate(geo.t1, range)}</text>
          <Series pts={market ?? []} x={geo.x} y={geo.y} cls="perf-line idx" />
          <Series pts={folio?.pts ?? []} x={geo.x} y={geo.y} cls="perf-line folio" base={geo.y(0)} fill={`url(#${gid}-f)`} />
          {folio && folio.pts.length > 1 && (
            <g aria-hidden="true">
              <circle className="perf-end-ring" cx={geo.x(folio.pts[folio.pts.length - 1].t)} cy={geo.y(folio.pts[folio.pts.length - 1].p)} r="8" />
              <circle className="perf-end folio" cx={geo.x(folio.pts[folio.pts.length - 1].t)} cy={geo.y(folio.pts[folio.pts.length - 1].p)} r="4" />
            </g>
          )}
          {hoverT !== null && hover !== null && hover >= L && hover <= W - R && (() => {
            const m = near(market ?? undefined, hoverT), f = near(folio?.pts, hoverT);
            return (
              <g>
                <line className="perf-cursor" x1={hover} x2={hover} y1={T} y2={H - B} />
                {m && <circle className="perf-dot idx" cx={geo.x(m.t)} cy={geo.y(m.p)} r="3.5" />}
                {f && <circle className="perf-dot folio" cx={geo.x(f.t)} cy={geo.y(f.p)} r="3.5" />}
                <g transform={`translate(${hover > W / 2 ? hover - 168 : hover + 12} ${T + 6})`}>
                  <rect className="perf-tipbox" width="156" height={f && m ? 62 : 44} rx="10" />
                  <text className="perf-tipdate" x="12" y="19">{fmtDate(hoverT, range)}</text>
                  {f && <><circle className="perf-dot folio" cx="14" cy="34" r="4" /><text className="perf-tip" x="24" y="38">You {fmtPct(f.p)}</text></>}
                  {m && <><circle className="perf-dot idx" cx="14" cy={f ? 52 : 34} r="4" /><text className="perf-tip" x="24" y={f ? 56 : 38}>{name} {fmtPct(m.p)}</text></>}
                </g>
              </g>
            );
          })()}
        </svg>
      )}
      {folio && folio.pts.length < 2 && <p className="lbl">Your portfolio line builds up from the first day this app tracked it{folio.since ? ` (${new Date(folio.since).toLocaleDateString("en-US", { month: "short", day: "numeric" })})` : ""}, adding a point every few minutes while the market is open.</p>}
      {shortHistory && folio && folio.pts.length >= 2 && <p className="lbl">Your portfolio history starts {new Date(folio.pts[0].t).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}, the first day this app tracked it, so it is shorter than this range.</p>}
    </section>
  );
}
