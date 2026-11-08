import { useEffect, useState } from "react";
import { getJson } from "../api/client";
import type { HarvestView } from "../api/types";
import { formatMoney, formatPct } from "../lib/format";

/** Tax-loss harvesting, worked out when the panel opens. */
export function HarvestPanel({ onClose, onOpen }: { onClose: () => void; onOpen: (symbol: string) => void }) {
  const [view, setView] = useState<HarvestView | "failed" | null>(null);
  useEffect(() => {
    let live = true;
    getJson<HarvestView>("/api/harvest").then((v) => live && setView(v), () => live && setView("failed"));
    return () => {
      live = false;
    };
  }, []);
  const v = view && view !== "failed" ? view : null;
  return (
    <div className="modal-back" role="presentation" onClick={onClose}>
      <section className="modal" role="dialog" aria-modal="true" aria-label="Tax-loss harvesting" onClick={(e) => e.stopPropagation()}>
        <div className="row top">
          <div>
            <h2 className="signal-title">Tax-loss harvesting</h2>
            <span className="lbl">Holdings down enough to sell for a loss, across all accounts</span>
          </div>
          <button type="button" className="icon-btn" onClick={onClose}>Close</button>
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
    </div>
  );
}
