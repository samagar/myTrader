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

/** Which kinds of practice trade have paid (R is profit as a multiple of what you risked), with one line on
 *  what to lean on and what to drop once a few results are in. */
export function TradeLessons() {
  const view = usePoll<PaperView>("/api/paper", 60_000);
  // a trade you sold yourself is your override, not a result of the idea, so it is not scored here
  const closed = (view?.closed ?? []).filter((r) => r.state !== "override");
  const groups = group(closed, (r) => `${r.style === "swing" ? "Swing" : "Day"} ${r.side === "long" ? "longs" : "shorts"}`);
  const firm = groups.filter((g) => g.trades >= 3);
  const best = firm[0], worst = firm[firm.length - 1];
  return (
    <section className="card stack tight" aria-label="Practice scorecard">
      <h2 className="h">Practice scorecard</h2>
      {closed.length === 0 && <p className="lbl">No closed practice trades yet. Each one that closes is scored here.</p>}
      {groups.length > 0 && (
        <div className="ap-scroll">
          <table className="ap-table">
            <thead><tr><th>Kind</th><th>Trades</th><th>Won</th><th>Avg R</th></tr></thead>
            <tbody>
              {groups.map((g) => (
                <tr key={g.name}>
                  <td><b>{g.name}</b></td><td className="num">{g.trades}</td><td className="num">{Math.round((g.wins / g.trades) * 100)}%</td>
                  <td><b className={`num ${g.avgR < 0 ? "down" : "up"}`}>{g.avgR >= 0 ? "+" : "−"}{Math.abs(g.avgR).toFixed(2)}R</b></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {best && worst && best.name !== worst.name && best.avgR > 0 && worst.avgR < 0
        ? <p className="callout">Lean on <b>{best.name.toLowerCase()}</b>, go easy on <b>{worst.name.toLowerCase()}</b>.</p>
        : closed.length > 0 && <p className="lbl note">{closed.length < 10 ? `Only ${closed.length} closed so far, a hint not a rule.` : "No clear winner or loser yet."}</p>}
    </section>
  );
}
