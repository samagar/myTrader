import { useEffect, useMemo, useState } from "react";
import { getJson, usePoll } from "../api/client";
import type { LiveCheckView, MorningView, Signal } from "../api/types";
import { formatPct, isNegative } from "../lib/format";

const FILTERS = ["All", "Buy", "Short", "Swing", "Day", "Watchlist"] as const;
type Filter = (typeof FILTERS)[number];
const TOP = 5;

export interface Idea {
  symbol: string;
  side: "buy" | "short" | "watch";
  style: "day" | "swing";
  bounce?: boolean; // oversold downtrend: short the bounce, not the low
  change: string | null;
  conviction: number;
  watched: boolean;
  tag: boolean; // passed the Trade now rules, live
}

function matches(i: Idea, f: Filter): boolean {
  if (f === "All") return i.side !== "watch";
  if (f === "Buy") return i.side === "buy";
  if (f === "Short") return i.side === "short";
  if (f === "Swing") return i.style === "swing" && i.side !== "watch";
  if (f === "Day") return i.style === "day" && i.side !== "watch";
  return i.watched;
}

/** Ideas from the morning list and the watchlist, with live Trade now signals folded in. */
export function buildIdeas(view: MorningView | null, signals: Signal[] | null): Idea[] {
  const byKey = new Map<string, Idea>();
  const watchedSet = new Set((view?.watchlist ?? []).map((e) => e.symbol));
  for (const e of [...(view?.picks ?? []), ...(view?.watchlist ?? [])]) {
    if (byKey.has(e.symbol)) continue;
    byKey.set(e.symbol, {
      symbol: e.symbol, side: e.side, style: e.style, bounce: e.setup === "bounce_short", change: e.change_pct,
      conviction: e.conviction, watched: watchedSet.has(e.symbol), tag: false,
    });
  }
  for (const s of signals ?? []) {
    if (s.state !== "open") continue;
    const known = byKey.get(s.symbol);
    if (known) known.tag = true;
    else byKey.set(s.symbol, {
      symbol: s.symbol, side: s.side === "long" ? "buy" : "short", style: s.style === "swing" ? "swing" : "day",
      change: null, conviction: s.score, watched: false, tag: true,
    });
  }
  // Trade now first, then the server's order: it deals swing, day and bounce ideas out in turn
  return [...byKey.values()].sort((a, b) => Number(b.tag) - Number(a.tag));
}

/** While the market is open, run the live rules on the top ideas and note which ones pass. */
export function useLiveTags(symbols: string[], marketOpen: boolean): Set<string> {
  const [passed, setPassed] = useState<Set<string>>(new Set());
  const key = symbols.join(",");
  useEffect(() => {
    if (!marketOpen || symbols.length === 0) {
      setPassed(new Set());
      return;
    }
    let live = true;
    const run = async () => {
      const results = await Promise.all(symbols.map((s) =>
        getJson<LiveCheckView>(`/api/symbol/${encodeURIComponent(s)}/live`).then(
          (v) => (v.state === "ok" && v.rules?.some((r) => r.status === "firing" && r.allowed) ? s : null),
          () => null,
        )));
      if (live) setPassed(new Set(results.filter((s): s is string => s !== null)));
    };
    run();
    const timer = setInterval(run, 90_000);
    return () => {
      live = false;
      clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, marketOpen]);
  return passed;
}

export interface OpeningRange { high: string; low: string; price: string | null; state: "above" | "below" | "inside" | "unknown" }

const RANGE_WORDS = { above: "broke up", below: "broke down", inside: "inside range", unknown: "range" } as const;

function Pill({ i, top, range, onOpen }: { i: Idea; top: boolean; range?: OpeningRange; onOpen: (s: string) => void }) {
  const up = i.side === "buy";
  return (
    <li>
      <button type="button" className={`idea-pill${top ? " top" : ""}`} data-side={i.side} onClick={() => onOpen(i.symbol)}
        title={i.bounce ? "Bounce short: oversold in a downtrend, so wait for a bounce, then short (2 to 5 sessions)" : i.style === "swing" ? "Swing: hold a few days (about 2 to 5 sessions)" : "Day: in and out the same day"}
        aria-label={`${i.symbol} ${up ? "buy" : "short"} ${i.style}${i.tag ? ", Trade now" : ""}`}>
        <b>{i.symbol}</b>
        <span className={`arrow ${up ? "up" : "down"}`} aria-hidden="true">{up ? "▲" : "▼"}</span>
        <span className="kind">{i.side === "watch" ? "Watch" : i.bounce ? "Bounce" : i.style === "swing" ? "Swing" : "Day"}</span>
        {i.change !== null && <span className={`chg ${isNegative(i.change) ? "down" : "up"}`}>{formatPct(i.change, { signed: true })}</span>}
        {i.tag && <span className="now-tag">Trade now</span>}
        {range && (
          <span className={`orb ${range.state}`} title={`Opening range 9:30–9:40: ${Number(range.low).toFixed(2)} to ${Number(range.high).toFixed(2)}`}>
            {RANGE_WORDS[range.state]} {Number(range.low).toFixed(2)}–{Number(range.high).toFixed(2)}
          </span>
        )}
      </button>
    </li>
  );
}

const closeLabel = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric" });

/** Section 1: what to consider for trading. The top five first, then the rest. */
export function Contenders({ view, signals, marketOpen, onOpen }: {
  view: MorningView | null; signals: Signal[] | null; marketOpen: boolean; onOpen: (s: string) => void;
}) {
  const [filter, setFilter] = useState<Filter>("All");
  const base = useMemo(() => buildIdeas(view, signals), [view, signals]);
  const topSymbols = useMemo(() => base.filter((i) => i.side !== "watch").slice(0, TOP).map((i) => i.symbol), [base]);
  const passed = useLiveTags(topSymbols, marketOpen);
  const daySymbols = useMemo(() => base.filter((i) => i.style === "day" && i.side !== "watch").slice(0, 12).map((i) => i.symbol), [base]);
  const ranges = usePoll<Record<string, OpeningRange>>(marketOpen && daySymbols.length ? `/api/opening-range?symbols=${daySymbols.join(",")}` : "/api/opening-range", 60_000);
  const ideas = useMemo(() => base.map((i) => (passed.has(i.symbol) ? { ...i, tag: true } : i)), [base, passed]);
  const [updated, setUpdated] = useState<string | null>(null);
  useEffect(() => {
    if (view) setUpdated(new Date().toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }));
  }, [view]);
  const list = ideas.filter((i) => matches(i, filter));
  const top = list.slice(0, TOP);
  const rest = list.slice(TOP);

  return (
    <section className="stack tight" aria-label="Consider for trading">
      <div className="toolbar">
        <div className="filters" role="group" aria-label="Filter ideas">
          {FILTERS.map((f) => (
            <button key={f} type="button" className="chip-button" aria-pressed={f === filter} onClick={() => setFilter(f)}>{f}</button>
          ))}
        </div>
      </div>
      <p className="lbl sub status-line">
        {view?.building ? "Updating… " : ""}
        {marketOpen
          ? `Last update ${updated ?? "just now"}`
          : view?.as_of ? `Market close ${closeLabel(view.as_of)} + overnight` : ""}
      </p>
      <div className="legend" aria-label="Legend">
        <span className="legend-group"><span><span className="swatch buy" /> Buy</span><span><span className="swatch short" /> Short (Short Sell)</span></span>
        <span className="legend-group"><span><b>Swing</b> (2-5 days)</span><span><b>Long</b> (weeks or more)</span><span><b>Day</b> (Same Day)</span><span><b>Bounce</b> (short the rebound)</span></span>
      </div>
      {view === null && <p className="card lbl">Loading…</p>}
      {view && list.length === 0 && (
        <p className="card lbl">{view.building ? "Building today's list. The first time takes a minute or two." : "Nothing matches this filter."}</p>
      )}
      {top.length > 0 && (
        <div className="stack tight">
          <h3 className="h">Top {top.length} contenders</h3>
          <ul className="plain idea-grid" aria-label="Top contenders">{top.map((i) => <Pill key={i.symbol} i={i} top range={ranges?.[i.symbol]} onOpen={onOpen} />)}</ul>
        </div>
      )}
      {rest.length > 0 && (
        <div className="stack tight">
          <h3 className="h">The rest</h3>
          <ul className="plain idea-grid" aria-label="Other ideas">{rest.map((i) => <Pill key={i.symbol} i={i} top={false} range={ranges?.[i.symbol]} onOpen={onOpen} />)}</ul>
        </div>
      )}
    </section>
  );
}
