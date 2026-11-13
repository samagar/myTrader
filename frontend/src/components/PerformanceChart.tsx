import { useEffect, useMemo, useState } from "react";
import { getJson } from "../api/client";
import type { ChartRange, MarketHistoryView, PortfolioHistoryView } from "../api/types";

export const RANGES: ChartRange[] = ["1D", "1W", "1M", "3M", "6M", "1Y", "5Y"];
const INDEXES = [["SPY", "S&P 500"], ["QQQ", "Nasdaq 100"], ["DIA", "Dow"], ["IWM", "Russell 2000"]] as const;
const W = 760, H = 250, L = 46, R = 14, T = 12, B = 26;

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

function Line({ pts, x, y, cls }: { pts: Pt[]; x: (t: number) => number; y: (p: number) => number; cls: string }) {
  if (pts.length < 2) return pts.length === 1 ? <circle className={cls} cx={x(pts[0].t)} cy={y(pts[0].p)} r="3" /> : null;
  return <polyline className={cls} fill="none" points={pts.map((q) => `${x(q.t).toFixed(1)},${y(q.p).toFixed(1)}`).join(" ")} />;
}

/** Portfolio and an index fund on one chart, both as % change over the chosen range. */
export function PerformanceChart() {
  const [range, setRange] = useState<ChartRange>("1M");
  const [index, setIndex] = useState<string>("SPY");
  const [market, setMarket] = useState<Pt[] | null>(null);
  const [folio, setFolio] = useState<{ pts: Pt[]; since: string | null } | null>(null);
  const [hover, setHover] = useState<number | null>(null);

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
          <select aria-label="Compare with" className="perf-select" value={index} onChange={(e) => setIndex(e.target.value)}>
            {INDEXES.map(([s, n]) => <option key={s} value={s}>{n}</option>)}
          </select>
          <div className="pills" role="group" aria-label="Time range">
            {RANGES.map((r) => <button key={r} type="button" className="pill-btn" aria-pressed={range === r} onClick={() => setRange(r)}>{r}</button>)}
          </div>
        </div>
      </div>
      <div className="perf-legend">
        <span className="perf-key folio">Your portfolio {fEnd !== null && <b className={fEnd >= 0 ? "up" : "down"}>{fmtPct(fEnd)}</b>}</span>
        <span className="perf-key idx">{name} {mEnd !== null && <b className={mEnd >= 0 ? "up" : "down"}>{fmtPct(mEnd)}</b>}</span>
      </div>
      {!geo ? (
        <p className="lbl perf-empty">{market === null || folio === null ? "Loading…" : "No history to show for this range yet."}</p>
      ) : (
        <svg className="perf-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Percent change over ${range}: your portfolio compared with ${name}`}
          onMouseMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); setHover(((e.clientX - r.left) / r.width) * W); }} onMouseLeave={() => setHover(null)}>
          {[geo.hi, (geo.hi + geo.lo) / 2, geo.lo].map((v, i) => (
            <g key={i}><line className="perf-grid" x1={L} x2={W - R} y1={geo.y(v)} y2={geo.y(v)} /><text className="perf-tick" x={L - 6} y={geo.y(v) + 4} textAnchor="end">{fmtPct(v)}</text></g>
          ))}
          <line className="perf-zero" x1={L} x2={W - R} y1={geo.y(0)} y2={geo.y(0)} />
          <text className="perf-tick" x={L} y={H - 6}>{fmtDate(geo.t0, range)}</text>
          <text className="perf-tick" x={W - R} y={H - 6} textAnchor="end">{fmtDate(geo.t1, range)}</text>
          <Line pts={market ?? []} x={geo.x} y={geo.y} cls="perf-line idx" />
          <Line pts={folio?.pts ?? []} x={geo.x} y={geo.y} cls="perf-line folio" />
          {hoverT !== null && hover !== null && hover >= L && hover <= W - R && (() => {
            const m = near(market ?? undefined, hoverT), f = near(folio?.pts, hoverT);
            return (
              <g>
                <line className="perf-cursor" x1={hover} x2={hover} y1={T} y2={H - B} />
                {m && <circle className="perf-dot idx" cx={geo.x(m.t)} cy={geo.y(m.p)} r="3.5" />}
                {f && <circle className="perf-dot folio" cx={geo.x(f.t)} cy={geo.y(f.p)} r="3.5" />}
                <text className="perf-tip" x={hover > W / 2 ? hover - 8 : hover + 8} y={T + 12} textAnchor={hover > W / 2 ? "end" : "start"}>
                  {fmtDate(hoverT, range)}{f ? ` · You ${fmtPct(f.p)}` : ""}{m ? ` · ${name} ${fmtPct(m.p)}` : ""}
                </text>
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
