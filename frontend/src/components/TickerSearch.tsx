import { AskSonnet } from "./AskSonnet";
import { SearchField } from "./SearchField";
import { useEffect, useState } from "react";
import { ApiError, getJson, request, sendJson } from "../api/client";
import type { SearchHit, SymbolView } from "../api/types";
import { formatPct, isNegative } from "../lib/format";
import { LiveCheck, PlanTiles } from "./LiveCheck";
import { PracticeButton } from "./PracticeButton";
import { Technicals } from "./Technicals";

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
  const a = v?.analysis ?? null;
  return (
    <div className="modal-back" role="presentation" onClick={onClose}>
      <section className="modal" role="dialog" aria-modal="true" aria-label={`${symbol} details`} onClick={(e) => e.stopPropagation()}>
        <div className="row top">
          <div>
            <h2 className="signal-title">{symbol}</h2>
            {v && <span className="lbl">{v.info.name}</span>}
          </div>
          <div className="row-gap">
            {v && <button type="button" className="icon-btn" aria-pressed={v.watching} onClick={() => toggleWatch(v.watching)}>{v.watching ? "★ Watching" : "☆ Watch"}</button>}
            <button type="button" className="icon-btn" onClick={onClose}>Close</button>
          </div>
        </div>
        {view === null && <p className="lbl">Loading…</p>}
        {view === "missing" && <p className="lbl">Couldn't find that ticker.</p>}
        {error && <p className="down note" role="alert">{error}</p>}
        {v && (
          <div className="stack">
            <div className="row">
              <span className="big-price num">${num(v.info.price)}</span>
              {v.info.change_pct !== null && <span className={isNegative(v.info.change_pct) ? "down" : "up"}>{formatPct(v.info.change_pct, { signed: true })}</span>}
              {a && <span className={`side ${a.side}`}>{a.side === "buy" ? "Buy" : a.side === "short" ? "Short" : "Watch"}{a.side !== "watch" ? ` · ${a.style === "swing" ? "Swing" : "Day"}` : ""} · {a.conviction}</span>}
            </div>
            <div className="plan">
              <div className="tile"><span className="lbl">Market cap</span><b>{compact(v.info.market_cap)}</b></div>
              <div className="tile"><span className="lbl">P/E</span><b>{num(v.info.pe, 1)}</b></div>
              <div className="tile"><span className="lbl">52-week range</span><b>${num(v.info.low_52w, 0)}–${num(v.info.high_52w, 0)}</b></div>
              <div className="tile"><span className="lbl">Avg volume</span><b>{compact(v.info.avg_volume)}</b></div>
              <div className="tile"><span className="lbl">Beta</span><b>{num(v.info.beta)}</b></div>
              <div className="tile"><span className="lbl">Sector</span><b>{v.info.sector ?? "—"}</b></div>
            </div>
            {v.info.summary && <p className="lbl clamp3">{v.info.summary}</p>}
            {a && (
              <div className="callout">
                <b>On today's list</b>
                <ul>{a.why.map((w) => <li key={w}>{w}</li>)}</ul>
                {a.against.length > 0 && <ul className="warn">{a.against.map((w) => <li key={w}>{w}</li>)}</ul>}
              </div>
            )}
            {v.technicals ? (
              <div>
                <h3 className="h">Technical analysis</h3>
                <p className="lbl note">
                  Support ${num(v.technicals.support)} · Resistance ${num(v.technicals.resistance)} · Typical move {num(v.technicals.atr_pct, 1)}% a day
                </p>
                <Technicals readings={v.technicals.readings} />
              </div>
            ) : (
              <p className="lbl">Not enough price history here for a technical read.</p>
            )}
            {a?.plan && a.side !== "watch" && <PlanTiles plan={a.plan} side={a.side} />}
            {a?.plan && a.side !== "watch" && (
              <PracticeButton symbol={symbol} side={a.side === "buy" ? "long" : "short"} style={a.style} stop={a.plan.stop} target={a.plan.target} source="search" />
            )}
            <LiveCheck symbol={symbol} />
            <AskSonnet symbol={symbol} />
            {v.news.length > 0 && (
              <div>
                <h3 className="h">News</h3>
                {v.news.map((n) => (
                  <div key={n.url} className="news-item"><a href={n.url} target="_blank" rel="noopener noreferrer">{n.title}</a><span className="meta"><span className={`lean ${n.lean}`}>{n.lean}</span><span>{n.source}</span></span></div>
                ))}
              </div>
            )}
            {!a && <p className="lbl note">Not on today's list, so no buy or short call. Add it to your watchlist to analyse it every morning.</p>}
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
