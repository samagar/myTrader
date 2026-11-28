import { useEffect, useState } from "react";
import { getJson, usePoll } from "../api/client";
import type { PaperView, StrategiesView } from "../api/types";
import { closedIn, SPAN_LABEL, type Span } from "../lib/dailySummary";
import { formatMoney, isNegative } from "../lib/format";

const SPANS: Span[] = ["today", "week", "month", "all"];
const pct = (v: string | null) => (v === null ? "—" : `${Math.round(Number(v) * 100)}%`);
function Money({ v }: { v: string | number | null }) {
  if (v === null) return <span>—</span>;
  const t = String(v);
  return <b className={`num ${isNegative(t) ? "down" : Number(v) > 0 ? "up" : ""}`}>{formatMoney(t, { signed: true, cents: true })}</b>;
}

/** How each approach did, for the span chosen. Autopilot's trades are split by the strategy that placed them;
 *  your Manual practice trades have no strategy, so they are one line of their own. */
export function StrategyPerformance() {
  const [span, setSpan] = useState<Span>("month");
  const [view, setView] = useState<StrategiesView | null>(null);
  const manual = usePoll<PaperView>("/api/paper", 30_000);
  useEffect(() => {
    let live = true;
    const load = () => getJson<StrategiesView>(`/api/autopilot/strategies?span=${span}`).then((v) => live && setView(v), () => {});
    load();
    const t = setInterval(load, 30_000);
    return () => { live = false; clearInterval(t); };
  }, [span]);

  const mine = closedIn(manual?.closed ?? [], span);
  const wins = mine.filter((r) => Number(r.pnl ?? 0) > 0).length;
  const net = mine.reduce((s, r) => s + Number(r.pnl ?? 0), 0);
  const total = (view?.strategies ?? []).reduce((s, c) => s + c.stats.trades, 0);

  return (
    <section className="card st-perf" aria-label="Performance by strategy">
      <h2 className="h">Performance by strategy</h2>
      <div className="tr-chips" role="group" aria-label="Time span">
        {SPANS.map((s) => <button key={s} type="button" className="chip-button" aria-pressed={span === s} onClick={() => setSpan(s)}>{SPAN_LABEL[s]}</button>)}
      </div>
      <p className="lbl st-note">Trades that closed {span === "all" ? "so far" : span === "today" ? "today" : `in the last ${SPAN_LABEL[span].toLowerCase()}`}. {total < 20 && span === "all" ? `Only ${total} so far, so these are early signs, not proof.` : ""}</p>
      <div className="ap-scroll">
        <table className="ap-table">
          <thead><tr><th>Strategy</th><th>Trades</th><th>Win rate</th><th>Net P&amp;L</th><th>Profit factor</th><th>Max drawdown</th><th>Avg R</th></tr></thead>
          <tbody>
            {(view?.strategies ?? []).map((c) => (
              <tr key={c.id}>
                <td><b>{c.name}</b> <span className="lbl">Autopilot</span></td><td className="num">{c.stats.trades}</td><td className="num">{pct(c.stats.win_rate)}</td>
                <td>{c.stats.trades ? <Money v={c.stats.net} /> : "—"}</td>
                <td className="num">{c.stats.profit_factor ?? "—"}</td>
                <td>{c.stats.trades ? <Money v={c.stats.max_drawdown} /> : "—"}</td>
                <td className="num">{c.stats.expectancy_r ?? "—"}</td>
              </tr>
            ))}
            <tr>
              <td><b>Manual practice</b> <span className="lbl">you</span></td><td className="num">{mine.length}</td><td className="num">{mine.length ? `${Math.round((wins / mine.length) * 100)}%` : "—"}</td>
              <td>{mine.length ? <Money v={net} /> : "—"}</td><td className="num">—</td><td>—</td><td className="num">—</td>
            </tr>
          </tbody>
        </table>
      </div>
      {!view && <p className="lbl">Loading…</p>}
    </section>
  );
}
