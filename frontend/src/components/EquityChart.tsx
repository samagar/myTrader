import type { EquityPoint } from "../api/types";
import { formatMoney } from "../lib/format";
import { formatDay } from "../lib/time";

const W = 800;
const H = 190;
const PAD = 12;
const GRID = [0.2, 0.5, 0.8];

export type ChartData = { state: "loading" } | { state: "error" } | { state: "ready"; points: EquityPoint[] };

function geometry(points: EquityPoint[]) {
  const ys = points.map((p) => Number(p.equity));
  const lo = Math.min(...ys);
  const hi = Math.max(...ys);
  const span = hi - lo || 1;
  const x = (i: number) => (points.length === 1 ? W / 2 : (i * W) / (points.length - 1));
  const y = (v: number) => (hi === lo ? H / 2 : H - PAD - ((v - lo) / span) * (H - PAD * 2));
  return points.map((_, i) => ({ x: x(i), y: y(ys[i]) }));
}

/** Account value over time. It includes deposits, so the line is neutral rather than green or red. */
export function EquityChart({
  data, rangeLabel, liveEquity, today,
}: { data: ChartData; rangeLabel: string; liveEquity?: string | null; today?: string }) {
  if (data.state === "loading") return <p className="muted chart-empty">Loading account value.</p>;
  if (data.state === "error") {
    return <p className="muted chart-empty">{"Couldn't load account value history."}</p>;
  }
  const stored = data.points.filter((p) => Number.isFinite(Number(p.equity)));
  // Stored rows are start-of-day. When live equity is known it ends the chart, so the chart and
  // the header agree; it replaces today's start-of-day row.
  const hasNow = liveEquity != null && Number.isFinite(Number(liveEquity)) && !!today;
  const points = hasNow
    ? [...stored.filter((p) => p.day !== today), { day: today!, equity: liveEquity! }]
    : stored;
  if (points.length === 0) {
    return (
      <p className="muted chart-empty">
        No account value history yet. A point is added for each trading day the app syncs.
      </p>
    );
  }
  const first = points[0];
  const last = points[points.length - 1];
  const spots = geometry(points);
  const line = spots.map((s) => `${s.x.toFixed(1)},${s.y.toFixed(1)}`).join(" ");
  const summary =
    points.length === 1
      ? `Account value, ${rangeLabel}: ${formatMoney(first.equity)} on ${formatDay(first.day)}, one day recorded.`
      : `Account value, ${rangeLabel}: from ${formatMoney(first.equity)} on ${formatDay(first.day)} to ${formatMoney(last.equity)} ${hasNow ? "now" : `on ${formatDay(last.day)}`}.`;
  const end = spots[spots.length - 1];
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={summary}>
        {GRID.map((g) => (
          <line key={g} x1="0" x2={W} y1={H * g} y2={H * g} className="grid-line" vectorEffect="non-scaling-stroke" />
        ))}
        {points.length > 1 && (
          <polyline points={line} className="chart-line" vectorEffect="non-scaling-stroke" />
        )}
        {/* a zero-length line with a round cap is a dot that stays round when the chart stretches */}
        <line x1={end.x} x2={end.x + 0.01} y1={end.y} y2={end.y} className="chart-dot" vectorEffect="non-scaling-stroke" />
      </svg>
      <figcaption className="chart-caption">
        <span>
          {formatDay(first.day)} <strong>{formatMoney(first.equity)}</strong>
        </span>
        {points.length === 2 && <span className="muted">Two days recorded</span>}
        {points.length === 1 && <span className="muted">One day recorded</span>}
        <span>
          {hasNow ? "now" : formatDay(last.day)} <strong>{formatMoney(last.equity)}</strong>
        </span>
      </figcaption>
    </figure>
  );
}
