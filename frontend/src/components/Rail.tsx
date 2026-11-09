import { useState } from "react";
import { SearchField } from "./SearchField";
import { ApiError, request, sendJson } from "../api/client";
import type { MorningEntry } from "../api/types";
import { formatPct, isNegative } from "../lib/format";

/** The watchlist: always analysed in the morning and scanned live. Collapsible. */
export function WatchlistCard({ entries, missing, onOpen, onChange }: {
  entries: MorningEntry[]; missing: string[]; onOpen: (s: string) => void; onChange: () => void;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  const add = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError(null);
    try {
      await sendJson("POST", "/api/watchlist", { symbol: text });
      setText("");
      onChange();
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't add that.");
    }
  };
  const remove = async (s: string) => {
    await request(`/api/watchlist/${encodeURIComponent(s)}`, { method: "DELETE" });
    onChange();
  };

  return (
    <section className="card rail-card" aria-labelledby="watch-h">
      <button type="button" className="rail-head" aria-expanded={!collapsed} onClick={() => setCollapsed((c) => !c)}>
        <h2 className="h" id="watch-h">Watchlist</h2>
        <span className="lbl">{entries.length + missing.length} {collapsed ? "▸" : "▾"}</span>
      </button>
      {!collapsed && (
        <div className="stack tight">
          <form className="add-watch" onSubmit={add}>
            <SearchField label="Ticker to watch" placeholder="Add ticker" value={text} maxLength={7} onValue={setText} />
            <button type="submit" disabled={!text.trim()}>Add</button>
          </form>
          {error && <p className="down note" role="alert">{error}</p>}
          {entries.length + missing.length === 0 && <p className="lbl">Add a ticker to follow it here.</p>}
          <ul className="plain mini-list" aria-label="Watchlist">
            {entries.map((e) => (
              <li key={e.symbol}>
                <button type="button" className="mini" onClick={() => onOpen(e.symbol)}>
                  <b>{e.symbol}</b>
                  <span className={`side ${e.side}`}>{e.side === "buy" ? "Buy" : e.side === "short" ? "Short" : "Watch"}</span>
                  <span className={isNegative(e.change_pct) ? "down" : "up"}>{formatPct(e.change_pct, { signed: true })}</span>
                </button>
                <button type="button" className="x" aria-label={`Remove ${e.symbol}`} onClick={() => remove(e.symbol)}>×</button>
              </li>
            ))}
            {missing.map((s) => (
              <li key={s}>
                <button type="button" className="mini" onClick={() => onOpen(s)}><b>{s}</b><span className="lbl">no history</span><span /></button>
                <button type="button" className="x" aria-label={`Remove ${s}`} onClick={() => remove(s)}>×</button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
