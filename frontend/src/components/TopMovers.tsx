import { usePoll } from "../api/client";
import type { InPlayRow, MorningView } from "../api/types";
import { formatPct, isNegative } from "../lib/format";

/** The biggest movers, in a drawer beside the news. Live when prices are moving, else the last close. */
export function MoversDrawer({ inPlay, onOpen, onClose }: { inPlay: InPlayRow[] | null; onOpen: (s: string) => void; onClose: () => void }) {
  const morning = usePoll<MorningView>("/api/morning", 30_000);
  const live = (inPlay ?? []).filter((r) => r.change_pct !== null).map((r) => ({ symbol: r.symbol, change: r.change_pct as string, note: r.rvol === null ? "" : `${Number(r.rvol).toFixed(1)}× volume` }));
  const closed = [...(morning?.picks ?? []), ...(morning?.watchlist ?? [])].map((e) => ({ symbol: e.symbol, change: e.change_pct, note: "last close" }));
  const rows = (live.length > 0 ? live : closed)
    .sort((a, b) => Math.abs(Number(b.change)) - Math.abs(Number(a.change)))
    .filter((r, i, all) => all.findIndex((x) => x.symbol === r.symbol) === i)
    .slice(0, 14);
  return (
    <aside className="drawer movers" aria-label="Top movements">
      <div className="drawer-head">
        <h2>Top movements</h2>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Collapse top movements">⟩</button>
      </div>
      <p className="lbl sub">{live.length > 0 ? "Live moves, with volume." : "Moves at the last close."}</p>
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
    </aside>
  );
}
