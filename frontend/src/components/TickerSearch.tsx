import { AskSonnet } from "./AskSonnet";
import { SearchField } from "./SearchField";
import { useEffect, useRef, useState } from "react";
import { ApiError, getJson, request, sendJson } from "../api/client";
import type { SearchHit, SymbolView } from "../api/types";
import { formatPct, isNegative } from "../lib/format";
import { SizeIdea } from "./SizeIdea";
import { LiveCheckButton, LiveCheckResult, PlanTiles, useLiveCheck } from "./LiveCheck";
import { PracticeButton } from "./PracticeButton";

function compact(n: number | null): string {
  if (n === null) return "—";
  const a = Math.abs(n);
  return a >= 1e12 ? `${(n / 1e12).toFixed(2)}T` : a >= 1e9 ? `${(n / 1e9).toFixed(1)}B` : a >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n.toLocaleString("en-US");
}
const num = (v: string | null, d = 2) => (v === null ? "—" : Number(v).toFixed(d));

/** Basic facts for any ticker; the full analysis when it is one we analysed. */
export function SymbolPanel({ symbol, onClose, onChange }: { symbol: string; onClose: () => void; onChange: () => void }) {
  const [view, setView] = useState<SymbolView | "missing" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLElement>(null);
  const check = useLiveCheck(symbol);
  const [chat, setChat] = useState(false);
  useEffect(() => {
    let live = true;
    setView(null);
    getJson<SymbolView>(`/api/symbol/${encodeURIComponent(symbol)}`).then(
      (v) => live && setView(v),
      () => live && setView("missing"),
    );
    return () => {
      live = false;
    };
  }, [symbol]);

  const toggleWatch = async (watching: boolean) => {
    setError(null);
    try {
      if (watching) await request(`/api/watchlist/${encodeURIComponent(symbol)}`, { method: "DELETE" });
      else await sendJson("POST", "/api/watchlist", { symbol });
      setView((v) => (v && v !== "missing" ? { ...v, watching: !watching } : v));
      onChange();
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't update the watchlist.");
    }
  };

  const v = view && view !== "missing" ? view : null;
  useEffect(() => {
    if (box.current) box.current.scrollTop = 0;
  }, [v === null]);
  const a = v?.analysis ?? null;
  const t = v?.technicals ?? null;
  const oneLiner = v ? (v.info.summary.split(/(?<=[.!?])\s/)[0] ?? "").trim() : "";
  const about = [v?.info.sector, v?.info.market_cap != null && v.info.market_cap >= 1e6 ? `${compact(v.info.market_cap)} market cap` : null].filter(Boolean).join(" · ");
  return (
    <div className="modal-back" role="presentation" onClick={onClose}>
      <section ref={box} className="modal" role="dialog" aria-modal="true" aria-label={`${symbol} details`} onClick={(e) => e.stopPropagation()}>
        <div className="row top">
          <div className="modal-title">
            <h2 className="signal-title">{symbol}</h2>
            {a && <span className={`side ${a.side}`}>{a.side === "buy" ? "Buy" : a.side === "short" ? "Short" : "Watch"}{a.side !== "watch" ? ` · ${a.style === "swing" ? "Swing" : "Day"}` : ""}</span>}
            {a && <span className="lbl">Typical move {num(a.atr_pct, 1)}% a day</span>}
          </div>
          <div className="row-gap">
            {v && <LiveCheckButton check={check} />}
            {v && <button type="button" className="icon-btn" aria-pressed={v.watching} onClick={() => toggleWatch(v.watching)}>{v.watching ? "★ Watching" : "☆ Watch"}</button>}
            <button type="button" className="icon-btn" onClick={onClose}>Close</button>
          </div>
        </div>
        <LiveCheckResult symbol={symbol} check={check} />
        {a?.plan && a.side !== "watch" && (
          <div className="play-trade" role="group" aria-label="Play Trade">
            <b className="h">Play Trade</b>
            <a className="btn-link" href={`https://robinhood.com/stocks/${encodeURIComponent(symbol)}`} target="_blank" rel="noopener noreferrer">
              {a.side === "buy" ? "Buy" : "Short"} on Robinhood ↗
            </a>
            <PracticeButton compact symbol={symbol} side={a.side === "buy" ? "long" : "short"} style={a.style} stop={a.plan.stop} target={a.plan.target} source="search" />
            <span className="lbl">Buy opens Robinhood, where you place it yourself. Practice uses pretend money.</span>
          </div>
        )}
        {view === null && <p className="lbl">Loading…</p>}
        {view === "missing" && <p className="lbl">Couldn't find that ticker.</p>}
        {error && <p className="down note" role="alert">{error}</p>}
        {v && (
          <div className="stack">
            <div className="row">
              <span className="lbl">{v.info.name}</span>
              <span>
                <b className="big-price num">${num(v.info.price)}</b>{" "}
                {v.info.change_pct !== null && <span className={isNegative(v.info.change_pct) ? "down" : "up"}>{formatPct(v.info.change_pct, { signed: true })}</span>}
              </span>
            </div>
            {a?.plan && a.side !== "watch" && <PlanTiles plan={a.plan} side={a.side} />}
            {a?.plan && a.side !== "watch" && <SizeIdea plan={a.plan} side={a.side} />}
            <details className="fold">
              <summary>Technicals</summary>
              <div className="plan compact">
                <div className="tile"><span className="lbl">Last close</span><b>${num(t ? t.close : v.info.previous_close)}</b></div>
                <div className="tile"><span className="lbl">Support</span><b>${num(t?.support ?? null)}</b></div>
                <div className="tile"><span className="lbl">Resistance</span><b>${num(t?.resistance ?? null)}</b></div>
              </div>
              {t ? (
                <ul className="plain read-chips" aria-label="Indicators">
                  {t.readings.map((r) => (
                    <li key={r.name} className="chip" data-stance={r.stance} title={r.note}>
                      {r.stance === "bull" ? "▲" : r.stance === "bear" ? "▼" : "•"} {r.name} <span className="num">{r.value}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="lbl">Not enough price history here for a technical read.</p>}
            </details>
            <div className="about stack tight">
              <h3 className="h">About</h3>
              <p className="clamp1">{oneLiner.startsWith(v.info.name) ? oneLiner : <><b>{v.info.name}</b>{oneLiner ? ` · ${oneLiner}` : ""}</>}</p>
              {about && <p className="lbl">{about}</p>}
              {a && a.why.length > 0 && <p className="clamp2"><b>Why it's on the list:</b> {a.why.slice(0, 2).join(" · ")}</p>}
              {a && a.against.length > 0 && <p className="clamp2 warn"><b>Against:</b> {a.against.slice(0, 1).join(" · ")}</p>}
              {!a && <p className="lbl">Not on today's list, so no buy or short call. Watch it to analyse it every morning.</p>}
              {v.news.slice(0, 2).map((n) => (
                <div key={n.url} className="news-item"><a href={n.url} target="_blank" rel="noopener noreferrer">{n.title}</a><span className="meta"><span className={`lean ${n.lean}`}>{n.lean}</span><span>{n.source}</span></span></div>
              ))}
            </div>
          </div>
        )}
        {v && (
          <div className="chat-dock">
            {chat && <div className="chat-pop"><AskSonnet symbol={symbol} /></div>}
            <button type="button" className="chat-fab" aria-expanded={chat} aria-label={chat ? "Close chat" : `Ask Sonnet about ${symbol}`} onClick={() => setChat((c) => !c)}>{chat ? "✕" : "💬"}</button>
          </div>
        )}
      </section>
    </div>
  );
}

export function TickerSearch({ onOpen }: { onOpen: (symbol: string) => void }) {
  const [text, setText] = useState("");
  const [hits, setHits] = useState<SearchHit[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const q = text.trim();
    if (!q) {
      setHits([]);
      return;
    }
    let live = true;
    const t = setTimeout(() => {
      getJson<SearchHit[]>(`/api/search?q=${encodeURIComponent(q)}`).then((h) => live && setHits(h), () => {});
    }, 250);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [text]);

  const pick = (symbol: string) => {
    setText("");
    setHits([]);
    setOpen(false);
    onOpen(symbol);
  };

  return (
    <div className="search" role="search">
      <SearchField
        label="Search any ticker"
        placeholder="Search any ticker or company"
        value={text}
        onValue={(v) => { setText(v); setOpen(true); }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && text.trim()) pick((hits[0]?.symbol ?? text.trim()).toUpperCase());
        }}
      />
      {open && hits.length > 0 && (
        <ul className="suggest plain" role="listbox">
          {hits.map((h) => (
            <li key={h.symbol}>
              <button type="button" role="option" aria-selected="false" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(h.symbol)}>
                <b>{h.symbol}</b><span className="lbl">{h.name}</span><span className="lbl">{h.exchange}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
