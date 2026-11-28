import { usePoll } from "../api/client";
import type { MarketRow } from "../api/types";
import { formatPct, isNegative } from "../lib/format";
import { MarketPulse } from "./MarketPulse";

/** One row of market index ETFs: price and change from the prior close. */
export function MarketBar() {
  const rows = usePoll<MarketRow[]>("/api/markets", 30_000);
  if (!rows || rows.length === 0) return null;
  return (
    <div className="market-row">
    <MarketPulse />
    <ul className="market-bar plain" aria-label="Market indexes">
      {rows.map((r) => (
        <li key={r.symbol} title={r.name}>
          <b>{r.symbol}</b>
          <span className="num">${Number(r.price).toFixed(2)}</span>
          <span className={isNegative(r.change_pct) ? "down" : "up"}>
            {isNegative(r.change_pct) ? "▼" : "▲"} {formatPct(r.change_pct, { signed: true })}
          </span>
        </li>
      ))}
    </ul>
    </div>
  );
}
