import { useEffect, useState, type ReactNode } from "react";
import { ApiError, getJson, request, sendJson } from "../api/client";
import type { MorningEntry, SymbolView } from "../api/types";
import { formatPct, isNegative } from "../lib/format";
import { useChatFocus } from "./ChatFocus";
import { LiveCheckButton, LiveCheckResult, useLiveCheck } from "./LiveCheck";
import { PriceChart, type Levels } from "./PriceChart";

const num = (v: string | null, d = 2) => (v === null ? "—" : Number(v).toFixed(d));

/** Everything about one stock, laid out to be read at a glance: the chart with the trade's levels, the
 *  technicals and headlines side by side, and whatever actions the caller wants for this mode. */
export function SymbolDetails({ symbol, levels, swing, actions, onChange, chatFocus = true }: {
  symbol: string;
  levels?: Levels;
  swing?: boolean;
  actions?: (analysis: MorningEntry | null) => ReactNode;
  onChange: () => void;
  chatFocus?: boolean; // a pop-out window does not take over what the chat is about
}) {
  const [view, setView] = useState<SymbolView | "missing" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const check = useLiveCheck(symbol);
  useChatFocus(chatFocus ? symbol : null);
  useEffect(() => {
    let live = true;
    setView(null);
    getJson<SymbolView>(`/api/symbol/${encodeURIComponent(symbol)}`).then((v) => live && setView(v), () => live && setView("missing"));
    return () => { live = false; };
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
  const t = v?.technicals ?? null;
  const oneLiner = v ? (v.info.summary.split(/(?<=[.!?])\s/)[0] ?? "").trim() : "";
  return (
    <section className="card symbol-pane" aria-label={`${symbol} details`}>
      <div className="row top">
        <div className="modal-title">
          <h2 className="signal-title">{symbol}</h2>
          {v && <span className="lbl">{v.info.name}</span>}
          {a && <span className={`side ${a.side}`}>{a.side === "buy" ? "Buy" : a.side === "short" ? "Short" : "Watch"}</span>}
        </div>
        <div className="row-gap">
          {v && <b className="num sd-price">${num(v.info.price)}</b>}
          {v?.info.change_pct != null && <span className={isNegative(v.info.change_pct) ? "down" : "up"}>{formatPct(v.info.change_pct, { signed: true })}</span>}
          {v && <LiveCheckButton check={check} />}
          {v && <button type="button" className="icon-btn" aria-pressed={v.watching} onClick={() => toggleWatch(v.watching)}>{v.watching ? "★ Watching" : "☆ Watch"}</button>}
          <a className="btn-link" href={`https://robinhood.com/stocks/${encodeURIComponent(symbol)}`} target="_blank" rel="noopener noreferrer">Robinhood ↗</a>
        </div>
      </div>
      <LiveCheckResult symbol={symbol} check={check} />
      {error && <p className="down note" role="alert">{error}</p>}
      {view === "missing" && <p className="lbl">Couldn't find that ticker.</p>}

      <PriceChart symbol={symbol} levels={levels} swing={swing} />

      {v && (
        <div className="sd-grid">
          <div>
            <h3 className="tr-day">Technicals</h3>
            {t ? (
              <>
                <p className="lbl sd-line">Support <b className="num">${num(t.support)}</b> · Resistance <b className="num">${num(t.resistance)}</b> · Typical move <b className="num">{num(t.atr_pct, 1)}%</b></p>
                <ul className="plain read-chips sd-chips" aria-label="Indicators">
                  {t.readings.map((r) => (
                    <li key={r.name} className="chip" data-stance={r.stance} title={r.note}>
                      {r.stance === "bull" ? "▲" : r.stance === "bear" ? "▼" : "•"} {r.name} <span className="num">{r.value}</span>
                    </li>
                  ))}
                </ul>
              </>
            ) : <p className="lbl">Not enough price history for a technical read.</p>}
          </div>
          <div>
            <h3 className="tr-day">Headlines</h3>
            {v.news.length === 0 && <p className="lbl">Nothing recent.</p>}
            <ul className="plain sd-news">
              {v.news.slice(0, 2).map((n) => (
                <li key={n.url}>
                  <span className={`lean-dot ${n.lean}`} aria-label={n.lean} title={n.lean} />
                  <a href={n.url} target="_blank" rel="noopener noreferrer">{n.title}</a>
                  <span className="lbl">{n.source}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {actions && <div className="sd-actions">{actions(a)}</div>}

      {v && (
        <div className="sd-about">
          {a && a.why.length > 0 && <p><b>Why:</b> {a.why.slice(0, 2).join(" · ")}</p>}
          {a && a.against.length > 0 && <p className="warn"><b>Against:</b> {a.against.slice(0, 1).join(" · ")}</p>}
          <p className="lbl">{oneLiner.startsWith(v.info.name) ? oneLiner : `${v.info.name}${oneLiner ? ` · ${oneLiner}` : ""}`}{v.info.sector ? ` (${v.info.sector})` : ""}</p>
        </div>
      )}
    </section>
  );
}
