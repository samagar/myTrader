import { useState } from "react";
import { ApiError, request, sendJson, usePoll } from "../api/client";
import type { MorningEntry, MorningView } from "../api/types";
import { formatPct, isNegative } from "../lib/format";
import { Technicals } from "./Technicals";

const SIDE = { buy: "Buy", short: "Short", watch: "Watch" } as const;

function Row({ e, picked, onPick }: { e: MorningEntry; picked: boolean; onPick: () => void }) {
  return (
    <li>
      <button type="button" className="pick" aria-pressed={picked} onClick={onPick}>
        <span className="row">
          <b className="signal-symbol">{e.symbol}</b>
          <span className={`side ${e.side}`}>{SIDE[e.side]}{e.side !== "watch" && e.style === "swing" ? " · Swing" : ""}</span>
        </span>
        <span className="row">
          <span className="lbl">${Number(e.close).toFixed(2)} <span className={isNegative(e.change_pct) ? "down" : "up"}>{formatPct(e.change_pct, { signed: true })}</span></span>
          <span className="lbl">Conviction {e.conviction}</span>
        </span>
        <span className="conv" aria-hidden="true"><i style={{ width: `${e.conviction}%` }} /></span>
        {e.why[0] && <span className="why">{e.why[0]}</span>}
      </button>
    </li>
  );
}

function Detail({ e, onRemove }: { e: MorningEntry; onRemove?: () => void }) {
  return (
    <section className="card stack" aria-label={`${e.symbol} detail`}>
      <div className="row top">
        <div>
          <h2 className="signal-title">{e.symbol}</h2>
          <span className={`side ${e.side}`}>{SIDE[e.side]}{e.style === "swing" && e.side !== "watch" ? " · Swing" : e.side !== "watch" ? " · Day" : ""}</span>
          <span className="lbl"> Conviction {e.conviction}/100 · as of {e.as_of}</span>
        </div>
        {onRemove && <button type="button" className="icon-btn" onClick={onRemove}>Remove from watchlist</button>}
      </div>
      <div className="plan">
        <div className="tile"><span className="lbl">Last close</span><b>${Number(e.close).toFixed(2)}</b><span className={isNegative(e.change_pct) ? "down" : "up"}>{formatPct(e.change_pct, { signed: true })}</span></div>
        <div className="tile"><span className="lbl">Support (20 days)</span><b>${Number(e.support).toFixed(2)}</b></div>
        <div className="tile"><span className="lbl">Resistance (20 days)</span><b>${Number(e.resistance).toFixed(2)}</b></div>
        <div className="tile"><span className="lbl">Typical move</span><b>{Number(e.atr_pct).toFixed(1)}% a day</b><span className="lbl">2%+ range on {Number(e.two_pct_days).toFixed(0)}% of days</span></div>
      </div>
      {e.why.length > 0 && (
        <div><h3 className="h">Why it's on the list</h3><ul>{e.why.map((w) => <li key={w}>{w}</li>)}</ul></div>
      )}
      {e.against.length > 0 && (
        <div><h3 className="h warn">Against it</h3><ul>{e.against.map((w) => <li key={w}>{w}</li>)}</ul></div>
      )}
      <div><h3 className="h">Technical analysis</h3><Technicals readings={e.readings} /></div>
      <div>
        <h3 className="h">News</h3>
        {e.news.length === 0 && <p className="lbl">No headlines in the last 2 days.</p>}
        {e.news.map((n) => (
          <div key={n.url} className="news-item">
            <a href={n.url} target="_blank" rel="noopener noreferrer">{n.title}</a>
            <span className="meta">{n.catalyst && <span>{n.catalyst}</span>}<span className={`lean ${n.lean}`}>{n.lean}</span><span>{n.source}</span></span>
          </div>
        ))}
      </div>
      <p className="lbl note">Conviction is a rating of how many indicators and headlines agree, not a probability. History through the last close; confirm the price before acting.</p>
    </section>
  );
}

export function MorningList() {
  const polled = usePoll<MorningView>("/api/morning", 5_000);
  const [picked, setPicked] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const view = polled;

  const all = [...(view?.picks ?? []), ...(view?.watchlist ?? [])];
  const selected = all.find((e) => e.symbol === picked) ?? all[0] ?? null;

  const add = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError(null);
    try {
      await sendJson("POST", "/api/watchlist", { symbol: text });
      setText("");
      setPicked(text.trim().toUpperCase());
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't add that.");
    }
  };
  const remove = async (symbol: string) => {
    await request("/api/watchlist/" + encodeURIComponent(symbol), { method: "DELETE" });
    setPicked(null);
  };

  return (
    <section className="stack" aria-labelledby="morning-h">
      <div className="section-head">
        <h2 id="morning-h">Morning list</h2>
        <span className="lbl">
          {view?.as_of ? `Charts through ${view.as_of} close, plus overnight news. ` : ""}
          {view?.building ? "Updating…" : ""}
        </span>
      </div>
      {view === null && <p className="card lbl">Loading…</p>}
      {view && view.picks.length === 0 && !view.building && (
        <p className="card lbl">No picks yet. The list needs the daily price history and a stock universe; it builds once the app has data.</p>
      )}
      {view && view.picks.length === 0 && view.building && <p className="card lbl">Building today's list. The first time takes a minute or two.</p>}
      <div className="morning-grid">
        <div className="stack">
          <ul className="signal-list plain" aria-label="Picks">
            {view?.picks.map((e) => <Row key={e.symbol} e={e} picked={e.symbol === selected?.symbol} onPick={() => setPicked(e.symbol)} />)}
          </ul>
          <div className="card stack">
            <div className="section-head"><h3 className="h">Your watchlist</h3></div>
            <form className="add-watch" onSubmit={add}>
              <input aria-label="Ticker to watch" placeholder="Add ticker" value={text} maxLength={7} onChange={(e) => setText(e.target.value)} />
              <button type="submit" disabled={!text.trim()}>Add</button>
            </form>
            {error && <p className="down note" role="alert">{error}</p>}
            {view && view.watchlist.length === 0 && <p className="lbl">Nothing yet. Add a ticker and it is always analysed here and scanned live.</p>}
            <ul className="signal-list plain" aria-label="Watchlist">
              {view?.watchlist.map((e) => <Row key={e.symbol} e={e} picked={e.symbol === selected?.symbol} onPick={() => setPicked(e.symbol)} />)}
            </ul>
            {view?.no_data && view.no_data.length > 0 && <p className="lbl note">No price history for {view.no_data.join(", ")}.</p>}
          </div>
        </div>
        {selected ? <Detail key={selected.symbol} e={selected} onRemove={selected.source === "watchlist" ? () => remove(selected.symbol) : undefined} /> : <div />}
      </div>
    </section>
  );
}
