import type { InPlayRow } from "../api/types";
import { formatPct, isNegative } from "../lib/format";

export function InPlay({ rows }: { rows: InPlayRow[] | null }) {
  const list = (rows ?? []).slice(0, 12);
  return (
    <section className="card" aria-labelledby="play-h">
      <div className="row"><h2 className="h" id="play-h">In play</h2><span className="lbl">{rows?.length ?? 0} watched</span></div>
      {list.length === 0 && <p className="lbl">The watch list fills once the market data arrives.</p>}
      <ul className="plain">
        {list.map((r) => (
          <li key={r.symbol} className="play-row">
            <b>{r.symbol}</b>
            <span className="lbl">{r.rvol === null ? "—" : `${Number(r.rvol).toFixed(1)}×`}</span>
            <span className={isNegative(r.change_pct) ? "down" : "up"}>{formatPct(r.change_pct, { signed: true })}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
