import { usePoll } from "../api/client";
import type { MarketRow } from "../api/types";
import { marketTrend } from "../lib/trend";

const WORD = { up: "Market up", down: "Market down", flat: "Market flat" } as const;
const ARROW = { up: "▲", down: "▼", flat: "◆" } as const;

/** A single badge for the day: is the overall market up or down, and by how much (S&P, Nasdaq and Dow averaged). */
export function MarketPulse() {
  const rows = usePoll<MarketRow[]>("/api/markets", 30_000);
  const trend = rows ? marketTrend(rows) : null;
  if (!trend) return null;
  const pct = `${trend.avg >= 0 ? "+" : "−"}${Math.abs(trend.avg).toFixed(2)}%`;
  return (
    <div className="pulse" data-tone={trend.tone} role="status" aria-label={`${WORD[trend.tone]} ${pct}`} title={trend.text}>
      <span className="pulse-arrow" aria-hidden="true">{ARROW[trend.tone]}</span>
      <span className="pulse-word">{WORD[trend.tone]}</span>
      <b className="pulse-pct num">{pct}</b>
    </div>
  );
}
