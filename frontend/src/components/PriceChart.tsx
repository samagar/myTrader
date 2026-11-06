import { useLoad } from "../api/client";
import type { Bar, Signal } from "../api/types";
import { formatMoney } from "../lib/format";

const W = 860;
const H = 300;

/** Candles with the entry zone, stop and target. Number() is geometry only: labels use the strings. */
export function PriceChart({ signal }: { signal: Signal }) {
  const [loaded] = useLoad<Bar[]>(`/api/signals/${signal.id}/bars`);
  const label = `${signal.symbol} price chart with entry zone, stop and target`;
  if (loaded.state !== "ready" || loaded.data.length < 2) {
    return <div className="chart-empty lbl">{loaded.state === "loading" ? "Loading chart" : "No chart data yet"}</div>;
  }
  const bars = loaded.data.slice(-80);
  const levels = [signal.stop, signal.target, signal.entry_low, signal.entry_high].map(Number);
  const hi = Math.max(...bars.map((b) => Number(b.high)), ...levels);
  const lo = Math.min(...bars.map((b) => Number(b.low)), ...levels);
  const pad = (hi - lo) * 0.06 || 1;
  const y = (p: number) => ((hi + pad - p) / (hi - lo + 2 * pad)) * H;
  const step = W / bars.length;
  const line = (price: string, tone: string, text: string) => (
    <g key={text}>
      <line x1={0} x2={W} y1={y(Number(price))} y2={y(Number(price))} className={`level ${tone}`} />
      <text x={8} y={y(Number(price)) - 6} className={`level-label ${tone}`}>{text} {formatMoney(price, { cents: true })}</text>
    </g>
  );
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} className="price-chart" preserveAspectRatio="none">
      <rect x={0} width={W} y={y(Number(signal.entry_high))} className="zone"
        height={Math.max(y(Number(signal.entry_low)) - y(Number(signal.entry_high)), 2)} />
      {bars.map((b, i) => {
        const open = Number(b.open);
        const close = Number(b.close);
        const up = close >= open;
        const x = i * step + step / 2;
        return (
          <g key={b.ts} className={up ? "candle up" : "candle down"}>
            <line x1={x} x2={x} y1={y(Number(b.high))} y2={y(Number(b.low))} />
            <rect x={x - step * 0.32} width={step * 0.64} y={y(Math.max(open, close))}
              height={Math.max(Math.abs(y(open) - y(close)), 1.5)} />
          </g>
        );
      })}
      {line(signal.target, "up", "Target")}
      {line(signal.stop, "down", "Stop")}
    </svg>
  );
}
