import { useEffect, useState } from "react";
import { getJson } from "../api/client";
import type { HarvestView } from "../api/types";
import { formatMoney, formatPct } from "../lib/format";

/** Tax-loss harvesting. The server keeps the last result for half an hour, so opening is instant; Refresh works it out again. */
export function HarvestPanel({ onClose, onOpen, inline = false }: { onClose: () => void; onOpen: (symbol: string) => void; inline?: boolean }) {
  const [view, setView] = useState<HarvestView | "failed" | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const load = (refresh: boolean) => {
    setRefreshing(refresh);
    return getJson<HarvestView>(refresh ? "/api/harvest?refresh=true" : "/api/harvest").then(
      (v) => setView(v),
      () => setView((cur) => (cur && cur !== "failed" ? cur : "failed")), // a failed refresh keeps what was on screen
    ).finally(() => setRefreshing(false));
  };
  useEffect(() => { load(false); }, []);
  const v = view && view !== "failed" ? view : null;
  const updated = v ? new Date(v.as_of).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }) : null;
  const panel = (
      <section className={inline ? "card" : "modal"} aria-label="Tax-loss harvesting" {...(inline ? {} : { role: "dialog", "aria-modal": true, onClick: (e: React.MouseEvent) => e.stopPropagation() })}>
        <div className="row top">
          <div>
            <h2 className="signal-title">Tax-loss harvesting</h2>
            <span className="lbl">Holdings down enough to sell for a loss, across all accounts</span>
          </div>
          <div className="row-gap">
            {updated && <span className="lbl">Updated {updated}</span>}
            <button type="button" className="icon-btn" disabled={refreshing} onClick={() => load(true)}>{refreshing ? "Refreshing…" : "Refresh"}</button>
            {!inline && <button type="button" className="icon-btn" onClick={onClose}>Close</button>}
          </div>
        </div>
        {view === null && <p className="lbl">Checking your holdings…</p>}
        {view === "failed" && <p className="down note" role="alert">Couldn't work that out. Check that Robinhood is connected.</p>}
        {v && (
          <div className="stack">
            {v.candidates.length === 0 ? (
              <p className="card lbl">No long holding is down by $100 and 3% or more right now.</p>
            ) : (
              <>
                <p><b>{formatMoney(v.total_loss)}</b> of losses could be realized across {v.candidates.length} {v.candidates.length === 1 ? "lot" : "lots"}.</p>
                <ul className="plain stack tight" aria-label="Candidates">
                  {v.candidates.map((c) => (
                    <li key={`${c.account}-${c.symbol}`} className="card stack tight">
                      <div className="row">
                        <span><button type="button" className="link" onClick={() => onOpen(c.symbol)}><b>{c.symbol}</b></button> <span className="tag">{c.kind === "day" ? "Day" : "Regular"} {c.account}</span></span>
                        <span className="down num">−{formatMoney(c.loss)} ({formatPct(c.loss_pct)})</span>
                      </div>
                      <span className="lbl">{Number(c.qty).toLocaleString("en-US")} shares · cost ${Number(c.avg_cost).toFixed(2)} · now ${Number(c.price).toFixed(2)}</span>
                      {c.replacements.length > 0 && (
                        <span>Stay invested in the meantime: {c.replacements.map((r) => <button key={r} type="button" className="chip-btn" onClick={() => onOpen(r)}>{r}</button>)}{c.sector ? <span className="lbl"> ({c.sector})</span> : null}</span>
                      )}
                      {c.notes.map((n) => <span key={n} className="lbl">{n}</span>)}
                    </li>
                  ))}
                </ul>
              </>
            )}
            {v.skipped_shorts > 0 && <p className="lbl">{v.skipped_shorts} short {v.skipped_shorts === 1 ? "position was" : "positions were"} left out.</p>}
            <ul className="lbl">{v.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
          </div>
        )}
      </section>
  );
  return inline ? panel : <div className="modal-back" role="presentation" onClick={onClose}>{panel}</div>;
}
