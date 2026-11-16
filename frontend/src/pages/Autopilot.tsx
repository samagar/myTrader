import { useEffect, useMemo, useState } from "react";
import { ApiError, getJson, sendJson } from "../api/client";
import type { AutopilotDay, AutopilotView, PaperRow } from "../api/types";
import { PostMortem } from "../components/PostMortem";
import { formatMoney, formatPct, isNegative } from "../lib/format";

const STATUS: Record<AutopilotDay["status"], string> = {
  planned: "Planned, orders go in at the open",
  executed: "Orders placed",
  skipped: "Skipped",
  failed: "Failed",
};
const END: Record<string, string> = { open: "Open", target: "Hit target", stop: "Stopped out", timeout: "Timed out", manual: "Closed early" };

function Money({ v, signed = true }: { v: string | null; signed?: boolean }) {
  if (v === null) return <span>—</span>;
  return <span className={`num ${isNegative(v) ? "down" : Number(v) > 0 ? "up" : ""}`}>{formatMoney(v, { signed, cents: true })}</span>;
}

export function Autopilot() {
  const [view, setView] = useState<AutopilotView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const load = () => getJson<AutopilotView>("/api/autopilot").then((v) => live && setView(v), () => {});
    load();
    const t = setInterval(load, 15_000);
    return () => { live = false; clearInterval(t); };
  }, []);

  const act = async (key: string, path: string, body: unknown) => {
    setBusy(key);
    setError(null);
    try {
      setView(await sendJson<AutopilotView>("POST", path, body));
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "That did not work. Try again.");
    } finally {
      setBusy(null);
    }
  };

  // what Sonnet said about each trade, by trade id, so every row can show its reason
  const reasons = useMemo(() => {
    const m = new Map<number, string>();
    for (const d of view?.days ?? []) for (const r of d.results) if (r.trade_id !== undefined) m.set(r.trade_id, r.note);
    return m;
  }, [view]);

  if (!view) return <main className="page" id="main"><p className="lbl">Loading…</p></main>;
  const a = view.account;
  const ret = Number(a.start_balance) ? ((Number(a.equity) - Number(a.start_balance)) / Number(a.start_balance)) * 100 : 0;
  const today = view.days[0];
  const rows = (list: PaperRow[]) => list.map((r) => (
    <tr key={r.id}>
      <td><b>{r.symbol}</b> <span className={`side ${r.side === "long" ? "buy" : "short"}`}>{r.side === "long" ? "Long" : "Short"}</span> <span className="lbl">{r.style === "swing" ? "Swing" : "Day"}</span></td>
      <td className="num">{r.qty}</td>
      <td className="num">${Number(r.entry).toFixed(2)}</td>
      <td className="num">{r.exit_price ? `$${Number(r.exit_price).toFixed(2)}` : r.price ? `$${Number(r.price).toFixed(2)}` : "—"}</td>
      <td className="num">${Number(r.stop).toFixed(2)} / ${Number(r.target).toFixed(2)}</td>
      <td><Money v={r.pnl} /> {r.r_multiple !== null && <span className="lbl">{Number(r.r_multiple) >= 0 ? "+" : "−"}{Math.abs(Number(r.r_multiple)).toFixed(2)}R</span>}</td>
      <td>{END[r.state]}</td>
      <td className="ap-why">{reasons.get(r.id) ?? ""}</td>
    </tr>
  ));
  const head = (
    <thead><tr><th>Trade</th><th>Shares</th><th>Entry</th><th>Now / exit</th><th>Stop / target</th><th>P&amp;L</th><th>Status</th><th>Sonnet's reason</th></tr></thead>
  );

  return (
    <main className="page autopilot" id="main">
      <div className="ap-head">
        <div>
          <h1 className="page-title">Autopilot</h1>
          <p className="lbl">Sonnet trades its own pretend {formatMoney(a.start_balance)} every morning. Plan at 9:15, orders at the open, stops and targets followed all day. Nothing touches Robinhood.</p>
        </div>
        <div className="row-gap">
          <button type="button" className={`btn btn-sm ${view.enabled ? "" : "btn-primary"}`} aria-pressed={view.enabled} disabled={busy !== null}
            onClick={() => act("on", "/api/autopilot/enabled", { enabled: !view.enabled })}>{view.enabled ? "On · Pause" : "Paused · Turn on"}</button>
          <button type="button" className="btn btn-sm" disabled={busy !== null || !!view.unavailable} onClick={() => act("plan", "/api/autopilot/run", { phase: "plan" })}>{busy === "plan" ? "Asking Sonnet…" : "Plan now"}</button>
          <button type="button" className="btn btn-sm" disabled={busy !== null || today?.status !== "planned"} onClick={() => act("exec", "/api/autopilot/run", { phase: "execute" })}>Place orders now</button>
        </div>
      </div>
      {view.unavailable && <p className="note down" role="alert">{view.unavailable}</p>}
      {error && <p className="note down" role="alert">{error}</p>}

      <div className="ap-tiles">
        <div className="tile"><span className="lbl">Account value</span><b className="big-price num">{formatMoney(a.equity, { cents: true })}</b><span className={isNegative(String(ret)) ? "down" : "up"}>{formatPct(String(ret.toFixed(2)), { signed: true })} since start</span></div>
        <div className="tile"><span className="lbl">Cash</span><b className="big-price num">{formatMoney(a.cash, { cents: true })}</b></div>
        <div className="tile"><span className="lbl">Realized</span><b className="big-price"><Money v={a.realized} /></b></div>
        <div className="tile"><span className="lbl">Open P&amp;L</span><b className="big-price"><Money v={a.unrealized} /></b></div>
        <div className="tile"><span className="lbl">Closed trades</span><b className="big-price num">{a.stats.trades}</b><span className="lbl">{a.stats.win_rate !== null ? `${Math.round(Number(a.stats.win_rate) * 100)}% won` : "none yet"}</span></div>
      </div>

      {today && (
        <section className="ap-today" aria-label="Latest plan">
          <h2>{today.day} <span className={`ap-status ${today.status}`}>{STATUS[today.status]}</span></h2>
          {today.summary && <p>{today.summary}</p>}
          {today.note && <p className="lbl">{today.note}</p>}
          <ul className="ap-plan">
            {(today.plan.trades ?? []).map((t) => {
              const r = today.results.find((x) => x.action === "open" && x.symbol === t.symbol);
              const lean = t.style === "day" && !r?.ok; // a day trade's direction comes from the range break
              const side = r?.ok && r.side ? r.side : t.side;
              const stop = r?.ok && r.stop ? r.stop : t.stop;
              const target = r?.ok && r.target ? r.target : t.target;
              return (
                <li key={t.symbol}>
                  <b>{t.symbol}</b> <span className={`side ${side === "long" ? "buy" : "short"}`}>{side === "long" ? "Long" : "Short"}{lean ? " (lean)" : ""}</span> <span className="lbl">{t.style === "swing" ? "Swing" : "Day"}{lean ? "" : ` · stop $${Number(stop).toFixed(2)} · target $${Number(target).toFixed(2)}`}</span>
                  {r && (r.ok ? <span className="up"> · {r.qty} shares at ${Number(r.entry).toFixed(2)}</span> : r.waiting ? <span className="lbl"> · waiting for the 9:30–9:40 range to break</span> : <span className="down"> · not placed: {r.note}</span>)}
                  {r?.ok && t.style === "day" && <div className="lbl">{r.note.split(". ")[0]}.</div>}
                  <div className="lbl">{t.reason}</div>
                </li>
              );
            })}
            {(today.plan.closes ?? []).map((c) => <li key={`c${c.symbol}`}><b>Close {c.symbol}</b> <div className="lbl">{c.reason}</div></li>)}
            {(today.plan.trades ?? []).length === 0 && (today.plan.closes ?? []).length === 0 && today.status !== "failed" && <li className="lbl">No trades today.</li>}
          </ul>
        </section>
      )}

      <section aria-label="Open positions">
        <h2>Open positions</h2>
        {a.open.length === 0 ? <p className="lbl">Nothing open.</p> : <div className="ap-scroll"><table className="ap-table">{head}<tbody>{rows(a.open)}</tbody></table></div>}
      </section>
      <section aria-label="Closed trades">
        <h2>Closed trades</h2>
        {a.closed.length === 0 ? <p className="lbl">None yet. Results appear here as stops, targets and day-end closes happen.</p> : <div className="ap-scroll"><table className="ap-table">{head}<tbody>{rows(a.closed)}</tbody></table></div>}
      </section>
      <PostMortem />
      <section aria-label="Earlier days">
        <h2>Earlier days</h2>
        <ul className="ap-days">
          {view.days.slice(1).map((d) => (
            <li key={d.day}><b>{d.day}</b> <span className={`ap-status ${d.status}`}>{STATUS[d.status]}</span> <span className="lbl">{d.summary || d.note}</span></li>
          ))}
          {view.days.length <= 1 && <li className="lbl">{view.days.length === 0 ? "No days yet. The first plan is made at 9:15 ET on the next market day, or press Plan now." : "Nothing earlier yet."}</li>}
        </ul>
      </section>
    </main>
  );
}
