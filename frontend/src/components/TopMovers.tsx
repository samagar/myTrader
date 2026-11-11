import type { InPlayRow, MorningView } from "../api/types";
import { formatPct, isNegative } from "../lib/format";

/** Section 2: the biggest movers. Live when the market is moving, else the last close's moves. */
export function TopMovers({ inPlay, morning, onOpen }: { inPlay: InPlayRow[] | null; morning: MorningView | null; onOpen: (s: string) => void }) {
  const live = (inPlay ?? []).filter((r) => r.change_pct !== null).map((r) => ({ symbol: r.symbol, change: r.change_pct as string, note: r.rvol === null ? "" : `${Number(r.rvol).toFixed(1)}× volume` }));
  const closed = [...(morning?.picks ?? []), ...(morning?.watchlist ?? [])].map((e) => ({ symbol: e.symbol, change: e.change_pct, note: "last close" }));
  const rows = (live.length > 0 ? live : closed)
    .sort((a, b) => Math.abs(Number(b.change)) - Math.abs(Number(a.change)))
    .filter((r, i, all) => all.findIndex((x) => x.symbol === r.symbol) === i)
    .slice(0, 10);
  return (
    <section className="card" aria-labelledby="movers-h">
      <div className="row"><h2 className="h" id="movers-h">Top movements</h2><span className="lbl">{live.length > 0 ? "live" : "last close"}</span></div>
      {rows.length === 0 && <p className="lbl">Movers appear once prices arrive.</p>}
      <ul className="plain">
        {rows.map((r) => (
          <li key={r.symbol}>
            <button type="button" className="mover" onClick={() => onOpen(r.symbol)}>
              <b>{r.symbol}</b>
              <span className="lbl">{r.note}</span>
              <span className={isNegative(r.change) ? "down" : "up"}>{isNegative(r.change) ? "▼" : "▲"} {formatPct(r.change, { signed: true })}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
