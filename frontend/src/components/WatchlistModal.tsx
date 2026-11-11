import { useEffect, useState } from "react";
import { ApiError, getJson, request, sendJson } from "../api/client";
import { SearchField } from "./SearchField";

/** The watchlist as a modal: add or delete tickers. Clicking one opens its details. */
export function WatchlistModal({ onClose, onOpen, onChange }: {
  onClose: () => void; onOpen: (symbol: string) => void; onChange?: () => void;
}) {
  const [symbols, setSymbols] = useState<string[] | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getJson<string[]>("/api/watchlist").then((s) => live && setSymbols(s), () => live && setSymbols([]));
    return () => {
      live = false;
    };
  }, []);

  const add = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError(null);
    try {
      setSymbols(await sendJson<string[]>("POST", "/api/watchlist", { symbol: text }));
      setText("");
      onChange?.();
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't add that.");
    }
  };
  const remove = async (s: string) => {
    setError(null);
    try {
      await request(`/api/watchlist/${encodeURIComponent(s)}`, { method: "DELETE" });
      setSymbols((list) => (list ?? []).filter((x) => x !== s));
      onChange?.();
    } catch {
      setError("Couldn't remove that.");
    }
  };

  return (
    <div className="modal-back" role="presentation" onClick={onClose}>
      <section className="modal narrow" role="dialog" aria-modal="true" aria-label="Watchlist" onClick={(e) => e.stopPropagation()}>
        <div className="row top">
          <h2 className="signal-title">Watchlist</h2>
          <button type="button" className="icon-btn" onClick={onClose}>Close</button>
        </div>
        <p className="lbl">Followed names are analysed every morning and scanned live.</p>
        <form className="add-watch" onSubmit={add}>
          <SearchField label="Ticker to watch" placeholder="Add ticker" value={text} maxLength={7} onValue={setText} />
          <button type="submit" disabled={!text.trim()}>Add</button>
        </form>
        {error && <p className="down note" role="alert">{error}</p>}
        {symbols === null && <p className="lbl">Loading…</p>}
        {symbols?.length === 0 && <p className="lbl">Nothing watched yet.</p>}
        <ul className="plain mini-list" aria-label="Watched tickers">
          {symbols?.map((s) => (
            <li key={s}>
              <button type="button" className="mini" onClick={() => { onClose(); onOpen(s); }}><b>{s}</b><span /><span /></button>
              <button type="button" className="x" aria-label={`Remove ${s}`} onClick={() => remove(s)}>×</button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
