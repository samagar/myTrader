import type { StrategyRun } from "../api/types";
import { formatMoney } from "../lib/format";
import { dayHeading, etDay, etTime } from "../lib/when";

const money = (v: string) => formatMoney(v, { cents: true });
const side = (s: "long" | "short") => <span className={`side ${s === "long" ? "buy" : "short"}`}>{s === "long" ? "Long" : "Short"}</span>;

/** Every order a "run now" placed on the practice account, what was left out and why, and the totals. */
export function RunSummary({ run, heading = true }: { run: StrategyRun; heading?: boolean }) {
  const t = run.totals;
  return (
    <section className="card st-run" aria-label="Run summary">
      {heading && <h3 className="h">Run summary <span className="lbl">{dayHeading(etDay(run.ran_at))} · {etTime(run.ran_at)} · {run.strategy_name}</span></h3>}
      {!run.market_open && <p className="lbl">The market was closed, so orders were filled at the last price.</p>}
      {run.summary && <p>{run.summary}</p>}
      <p className="st-run-totals">
        <b>{t.placed} {t.placed === 1 ? "order" : "orders"}</b> placed{t.skipped > 0 && `, ${t.skipped} left out`} · <b>{money(t.cost)}</b> invested · <b>{money(t.risk)}</b> at risk if every stop is hit · {money(t.cash_after)} cash left
      </p>
      {run.orders.length === 0 && <p className="lbl">Nothing was placed.</p>}
      <ul className="plain st-run-orders" aria-label="Orders placed">
        {run.orders.map((o) => (
          <li key={o.trade_id} className="st-run-order">
            <div className="st-run-line">
              <b>{o.symbol}</b> {side(o.side)} <span className="lbl">{o.style === "swing" ? "Swing" : "Day"}</span>
              <span className="st-run-nums">{o.qty} shares at {money(o.entry)} · stop {money(o.stop)} · target {money(o.target)}</span>
              <span className="st-run-cost">{money(o.cost)} <span className="lbl">risk {money(o.risk)}</span></span>
            </div>
            <div className="lbl">{o.reason}</div>
          </li>
        ))}
      </ul>
      {run.skipped.length > 0 && (
        <>
          <h4 className="tr-day">Left out</h4>
          <ul className="plain st-run-orders" aria-label="Left out">
            {run.skipped.map((o) => <li key={o.symbol} className="st-run-order"><b>{o.symbol}</b> {side(o.side)} <span className="lbl">{o.style === "swing" ? "Swing" : "Day"} · {o.note}</span></li>)}
          </ul>
        </>
      )}
      <p className="lbl">Follow them under Trade, Manual practice. Practice money only.</p>
    </section>
  );
}
