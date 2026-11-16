import { usePoll } from "../api/client";
import type { PostMortemGroup, PostMortemView } from "../api/types";
import { formatMoney, isNegative } from "../lib/format";

const money = (v: string) => <span className={`num ${isNegative(v) ? "down" : Number(v) > 0 ? "up" : ""}`}>{formatMoney(v, { signed: true, cents: false })}</span>;

function Groups({ title, rows }: { title: string; rows: PostMortemGroup[] }) {
  return (
    <div className="pm-group">
      <h3>{title}</h3>
      <ul className="plain">
        {rows.map((g) => (
          <li key={g.name}><span>{g.name}</span> <span className="lbl">{g.n} trade{g.n === 1 ? "" : "s"}, {g.wins} won</span> {money(g.pnl)}</li>
        ))}
      </ul>
    </div>
  );
}

/** What happened to every closed trade, why, and which rules the book's own history supports. */
export function PostMortem() {
  const view = usePoll<PostMortemView>("/api/postmortem", 300_000);
  if (!view) return <section aria-label="Post-mortem"><h2>Post-mortem</h2><p className="lbl">Reading the minute bars for each closed trade…</p></section>;
  if (view.trades.length === 0) return <section aria-label="Post-mortem"><h2>Post-mortem</h2><p className="lbl">No closed trades yet.</p></section>;
  return (
    <section className="pm" aria-label="Post-mortem">
      <h2>Post-mortem</h2>
      <p className="lbl">{view.summary.n} closed trades, {money(view.summary.total)} in total. Every trade is replayed on real minute bars. "R" is the distance from entry to stop: -1R is a full stop-out.</p>

      <h3>Rule check</h3>
      <p className="lbl">Each rule is tested on the trades above using only what was known when they were opened. A rule needs about {view.min_trusted} matching trades before it should be trusted.</p>
      <ul className="pm-rules plain">
        {view.rules.map((r) => (
          <li key={r.id}>
            <b>{r.title}</b>
            <div>
              <span className={`pm-flag ${r.trusted ? "ok" : ""}`}>{r.matched} matched{r.trusted ? "" : ", too few to trust"}</span> {r.verdict}
              {r.symbols.length > 0 && <span className="lbl"> ({r.symbols.join(", ")})</span>}
            </div>
          </li>
        ))}
      </ul>

      <div className="pm-groups">
        <Groups title="By kind of trade" rows={view.summary.by_kind} />
        <Groups title="By how it ended" rows={view.summary.by_tag} />
        <Groups title="By setup" rows={view.summary.by_setup} />
      </div>

      <h3>Each trade</h3>
      <div className="ap-scroll">
        <table className="ap-table">
          <thead><tr><th>Day</th><th>Trade</th><th>Result</th><th>R</th><th>Best / worst</th><th>Minutes</th><th>Why it ended this way</th></tr></thead>
          <tbody>
            {view.trades.map((t) => (
              <tr key={`${t.book}${t.id}`}>
                <td>{t.day}</td>
                <td><b>{t.symbol}</b> <span className="lbl">{t.style === "swing" ? "Swing" : "Day"} {t.side}{t.book === "practice" ? " · Practice" : ""}</span></td>
                <td>{money(t.pnl)}</td>
                <td className="num">{Number(t.r).toFixed(2)}</td>
                <td className="num">+{Number(t.best_r).toFixed(2)} / −{Number(t.worst_r).toFixed(2)}</td>
                <td className="num">{t.minutes}</td>
                <td><b>{t.label}.</b> <span className="lbl">{t.why}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
