import { useState } from "react";
import type { MorningEntry, MorningView } from "../api/types";
import { formatPct, isNegative } from "../lib/format";
import { AskSonnet } from "./AskSonnet";
import { LiveCheck, PlanTiles } from "./LiveCheck";
import { PracticeButton } from "./PracticeButton";
import { Technicals } from "./Technicals";

const SIDE = { buy: "Buy", short: "Short", watch: "Watch" } as const;
const sideText = (e: MorningEntry) => `${SIDE[e.side]}${e.side !== "watch" ? (e.style === "swing" ? " · Swing" : " · Day") : ""}`;

function Row({ e, picked, onPick }: { e: MorningEntry; picked: boolean; onPick: () => void }) {
  return (
    <li>
      <button type="button" className="pick" aria-pressed={picked} onClick={onPick}>
        <span className="row">
          <b className="signal-symbol">{e.symbol}</b>
          <span className={`side ${e.side}`}>{sideText(e)}</span>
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

function Detail({ e, onOpen }: { e: MorningEntry; onOpen: (s: string) => void }) {
  return (
    <section className="card stack detail" aria-label={`${e.symbol} detail`}>
      <div className="row top">
        <div>
          <h2 className="signal-title">{e.symbol}</h2>
          <span className={`side ${e.side}`}>{sideText(e)}</span>
          <span className="lbl"> Conviction {e.conviction}/100 · as of {e.as_of}</span>
        </div>
        <button type="button" className="icon-btn" onClick={() => onOpen(e.symbol)}>Company info</button>
      </div>
      <div className="plan">
        <div className="tile"><span className="lbl">Last close</span><b>${Number(e.close).toFixed(2)}</b><span className={isNegative(e.change_pct) ? "down" : "up"}>{formatPct(e.change_pct, { signed: true })}</span></div>
        <div className="tile"><span className="lbl">Support (20 days)</span><b>${Number(e.support).toFixed(2)}</b></div>
        <div className="tile"><span className="lbl">Resistance (20 days)</span><b>${Number(e.resistance).toFixed(2)}</b></div>
        <div className="tile"><span className="lbl">Typical move</span><b>{Number(e.atr_pct).toFixed(1)}% a day</b><span className="lbl">2%+ range on {Number(e.two_pct_days).toFixed(0)}% of days</span></div>
      </div>
      {e.plan && e.side !== "watch" && <PlanTiles plan={e.plan} side={e.side} />}
      {e.plan && e.side !== "watch" && (
        <PracticeButton symbol={e.symbol} side={e.side === "buy" ? "long" : "short"} style={e.style} stop={e.plan.stop} target={e.plan.target} source="morning" />
      )}
      <LiveCheck symbol={e.symbol} />
      {e.why.length > 0 && <div><h3 className="h">Why it's on the list</h3><ul>{e.why.map((w) => <li key={w}>{w}</li>)}</ul></div>}
      {e.against.length > 0 && <div><h3 className="h warn">Against it</h3><ul>{e.against.map((w) => <li key={w}>{w}</li>)}</ul></div>}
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
      <AskSonnet symbol={e.symbol} />
      <p className="lbl note">Conviction rates how many indicators and headlines agree. It is not a probability. Charts run through the last close, so confirm the live price before acting.</p>
    </section>
  );
}

export function MorningList({ view, onOpen }: { view: MorningView | null; onOpen: (s: string) => void }) {
  const [picked, setPicked] = useState<string | null>(null);
  const [shown, setShown] = useState(8);
  const selected = view?.picks.find((e) => e.symbol === picked) ?? view?.picks[0] ?? null;
  return (
    <div className="stack">
      <p className="lbl sub">
        {view?.as_of ? `Charts through the ${view.as_of} close, plus overnight news. ` : ""}
        {view?.building ? "Updating…" : ""}
      </p>
      {view === null && <p className="card lbl">Loading…</p>}
      {view && view.picks.length === 0 && (
        <p className="card lbl">{view.building ? "Building today's list. The first time takes a minute or two." : "No picks yet. The list needs daily price history and a stock universe."}</p>
      )}
      {view && view.picks.length > 0 && (
        <div className="master-detail">
          <ul className="plain stack tight" aria-label="Picks">
            {view.picks.slice(0, shown).map((e) => <Row key={e.symbol} e={e} picked={e.symbol === selected?.symbol} onPick={() => setPicked(e.symbol)} />)}
            {shown < view.picks.length && (
              <li><button type="button" className="icon-btn more-ideas" onClick={() => setShown((n) => n + 8)}>More ideas ({view.picks.length - shown} left)</button></li>
            )}
          </ul>
          {selected && <Detail key={selected.symbol} e={selected} onOpen={onOpen} />}
        </div>
      )}
    </div>
  );
}
