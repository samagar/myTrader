import { usePoll } from "../api/client";
import type { PaperRow, PaperView } from "../api/types";

interface Group { name: string; trades: number; wins: number; avgR: number }

function group(rows: PaperRow[], key: (r: PaperRow) => string): Group[] {
  const by = new Map<string, PaperRow[]>();
  for (const r of rows) by.set(key(r), [...(by.get(key(r)) ?? []), r]);
  return [...by].map(([name, list]) => ({
    name, trades: list.length, wins: list.filter((r) => Number(r.pnl ?? 0) > 0).length,
    avgR: list.reduce((s, r) => s + Number(r.r_multiple ?? 0), 0) / list.length,
  })).sort((a, b) => b.avgR - a.avgR);
}

const SOURCE = { morning: "Morning idea", trade_now: "Trade now signal", search: "Searched ticker" } as const;

/** Learns from the practice trades that closed: which kinds of trade paid, which did not, and a
 *  plain note on what to change. It needs a few results before it says anything firm. */
export function TradeLessons() {
  const view = usePoll<PaperView>("/api/paper", 60_000);
  const closed = view?.closed ?? [];
  const groups = [
    ...group(closed, (r) => `${r.style === "swing" ? "Swing" : "Day"} ${r.side === "long" ? "longs" : "shorts"}`),
    ...group(closed, (r) => SOURCE[r.source]),
  ];
  const worst = groups.filter((g) => g.trades >= 3).sort((a, b) => a.avgR - b.avgR)[0];
  const best = groups.filter((g) => g.trades >= 3).sort((a, b) => b.avgR - a.avgR)[0];
  return (
    <section className="card stack tight" aria-label="What your trades teach">
      <h2 className="h">What your trades teach</h2>
      {closed.length === 0 && <p className="lbl">No closed practice trades yet. Each one that closes is scored in R (profit as a multiple of what you risked) and grouped here.</p>}
      {groups.length > 0 && (
        <ul className="plain stack tight">
          {groups.map((g) => (
            <li key={g.name} className="log-row">
              <b>{g.name}</b> <span className="lbl">· {g.trades} {g.trades === 1 ? "trade" : "trades"} · {Math.round((g.wins / g.trades) * 100)}% won · </span>
              <b className={g.avgR < 0 ? "down" : "up"}>{g.avgR >= 0 ? "+" : "−"}{Math.abs(g.avgR).toFixed(2)}R</b>
            </li>
          ))}
        </ul>
      )}
      {best && worst && best.name !== worst.name && best.avgR > 0 && worst.avgR < 0 && (
        <p className="callout">Rule idea: lean on <b>{best.name.toLowerCase()}</b> and stop taking <b>{worst.name.toLowerCase()}</b> until they improve. Re-check after 10 more trades; a few results can mislead.</p>
      )}
      {closed.length > 0 && closed.length < 10 && <p className="lbl note">Only {closed.length} closed so far. Treat this as a hint, not a rule.</p>}
    </section>
  );
}
