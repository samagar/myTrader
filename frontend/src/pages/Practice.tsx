import { useState } from "react";
import { ApiError, sendJson, usePoll } from "../api/client";
import type { PaperRow, PaperView } from "../api/types";
import { formatMoney } from "../lib/format";

const END = { open: "Open", target: "Hit target", stop: "Stopped out", timeout: "Timed out", manual: "Closed by you" } as const;
const SOURCE = { morning: "Morning list", trade_now: "Trade now", search: "Search" } as const;
const tone = (v: string | null) => (v === null ? "" : Number(v) < 0 ? "down" : Number(v) > 0 ? "up" : "");

function Position({ r, onClose }: { r: PaperRow; onClose: (id: number) => void }) {
  return (
    <li className="card position">
      <div className="row">
        <span><b>{r.symbol}</b> <span className="lbl">{r.side === "long" ? "Long" : "Short"} · {r.qty} shares · {SOURCE[r.source]}</span></span>
        <b className={`num ${tone(r.pnl)}`}>{r.pnl === null ? "—" : formatMoney(r.pnl, { signed: true, cents: true })}</b>
      </div>
      <div className="row lbl">
        <span>In ${Number(r.entry).toFixed(2)} · now {r.price === null ? "—" : `$${Number(r.price).toFixed(2)}`}</span>
        <span>Stop ${Number(r.stop).toFixed(2)} · Target ${Number(r.target).toFixed(2)}</span>
        <button type="button" className="icon-btn" onClick={() => onClose(r.id)}>Close now</button>
      </div>
    </li>
  );
}

export function Practice() {
  const polled = usePoll<PaperView>("/api/paper", 10_000);
  const [local, setLocal] = useState<PaperView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const view = local ?? polled;
  const act = async (path: string, body?: unknown) => {
    setError(null);
    try {
      setLocal(await sendJson<PaperView>("POST", path, body));
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "That didn't work. Try again.");
    }
  };
  const reset = () => {
    if (window.confirm("Wipe all practice trades and start again with $20,000?")) act("/api/paper/reset", { balance: "20000" });
  };
  return (
    <main className="page" id="main">
      <h1>Practice</h1>
      <div className="stack">
        <p className="lbl">
          A pretend account on real prices. Nothing here touches Robinhood or real money. Use "Practice this" on a
          Morning list pick, a Trade now signal or a searched ticker.
        </p>
        {error && <p className="note down" role="alert">{error}</p>}
        {view === null && <p className="card lbl">Loading…</p>}
        {view && (
          <>
            <section className="plan" aria-label="Practice account">
              <div className="tile"><span className="lbl">Equity</span><b className="num">{formatMoney(view.equity, { cents: true })}</b><span className="lbl">Started with {formatMoney(view.start_balance)}</span></div>
              <div className="tile"><span className="lbl">Buying power</span><b className="num">{formatMoney(view.cash, { cents: true })}</b></div>
              <div className="tile"><span className="lbl">Realized</span><b className={`num ${tone(view.realized)}`}>{formatMoney(view.realized, { signed: true, cents: true })}</b></div>
              <div className="tile"><span className="lbl">Open P&amp;L</span><b className={`num ${tone(view.unrealized)}`}>{formatMoney(view.unrealized, { signed: true, cents: true })}</b></div>
              <div className="tile">
                <span className="lbl">Record</span>
                <b className="num">{view.stats.trades} closed</b>
                <span className="lbl">{view.stats.win_rate === null ? "No results yet" : `${Math.round(Number(view.stats.win_rate) * 100)}% won · ${Number(view.stats.expectancy_r).toFixed(2)}R average`}</span>
              </div>
            </section>
            <section className="stack tight" aria-label="Open practice trades">
              <h2 className="h">Open trades</h2>
              {view.open.length === 0 && <p className="card lbl">Nothing open. Pick an idea and press Practice this.</p>}
              <ul className="plain stack tight">
                {view.open.map((r) => <Position key={r.id} r={r} onClose={(id) => act(`/api/paper/${id}/close`)} />)}
              </ul>
            </section>
            <section className="stack tight" aria-label="Closed practice trades">
              <h2 className="h">History</h2>
              {view.closed.length === 0 && <p className="lbl">No closed trades yet.</p>}
              <ul className="plain stack tight">
                {view.closed.map((r) => (
                  <li key={r.id} className="log-row">
                    <b>{r.symbol}</b> {r.side === "long" ? "long" : "short"} · {END[r.state]} ·{" "}
                    <b className={tone(r.pnl)}>{r.pnl === null ? "—" : formatMoney(r.pnl, { signed: true, cents: true })}</b>
                    <span className="lbl"> ({Number(r.r_multiple ?? 0).toFixed(2)}R) · {SOURCE[r.source]}</span>
                  </li>
                ))}
              </ul>
            </section>
            <div className="actions"><button type="button" className="icon-btn" onClick={reset}>Reset practice account</button></div>
          </>
        )}
        <p className="lbl note">
          Fills use the live price when you press the button, so they are kinder than real trading: no spread or
          slippage beyond that. If one minute touches both the stop and the target, the stop counts.
        </p>
      </div>
    </main>
  );
}
