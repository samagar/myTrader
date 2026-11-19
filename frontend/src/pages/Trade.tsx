import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { sendJson, usePoll } from "../api/client";
import type { AccountGroup, AccountsView, AutopilotView, LiveState, LongTermPick, LongTermView, MorningEntry, MorningView, PaperRow, PaperView } from "../api/types";
import { buildIdeas, useLiveTags, type OpeningRange } from "../components/Contenders";
import { DayCalendar } from "../components/DayCalendar";
import { HarvestPanel } from "../components/HarvestPanel";
import { PerformanceChart } from "../components/PerformanceChart";
import { timeText } from "../components/LongTermPicks";
import { MarketPulse } from "../components/MarketPulse";
import { PracticeButton } from "../components/PracticeButton";
import type { Levels } from "../components/PriceChart";
import { SymbolDetails } from "../components/SymbolDetails";
import { TickerSearch } from "../components/TickerSearch";
import { formatMoney, formatPct, isNegative } from "../lib/format";
import { dayHeading, daysAgo, etDay, etTime } from "../lib/when";

type Mode = "auto" | "manual" | "real";
type Pane = "trades" | "ideas" | "watch" | "perf" | "calendar" | "harvest";
type Kind2 = "all" | "regular" | "day";
type Kind = "All" | "Day" | "Swing";
type Span = "Today" | "5 days" | "30 days";
type Side = "Both" | "Long" | "Short";

const MODES: { id: Mode; label: string }[] = [
  { id: "auto", label: "Auto practice" },
  { id: "manual", label: "Manual practice" },
  { id: "real", label: "Real accounts" },
];
const END: Record<string, string> = { open: "Open", target: "Hit target", stop: "Stopped out", timeout: "Timed out", manual: "Closed early" };
const SPAN_DAYS: Record<Span, number> = { Today: 0, "5 days": 5, "30 days": 30 };
const RANGE_WORDS = { above: "broke up", below: "broke down", inside: "inside range", unknown: "range" } as const;
const rangeText = (r: OpeningRange) => `${RANGE_WORDS[r.state]} ${Number(r.low).toFixed(2)} to ${Number(r.high).toFixed(2)}`;
const STATUS_WORD = { buy_zone: "In the buy zone", wait_pullback: "Wait for a pullback", wait_trend: "Wait for the trend" } as const;
const longSub = (p: LongTermPick) => [
  STATUS_WORD[p.plan.status],
  `Entry $${Number(p.plan.entry_low).toFixed(0)} to $${Number(p.plan.entry_high).toFixed(0)}`,
  p.plan.target ? `Target $${Number(p.plan.target).toFixed(0)}` : null,
  p.plan.target ? timeText(p.plan.time).text : null,
].filter(Boolean).join(" · ");

function Chips<T extends string>({ label, options, value, onPick }: { label: string; options: readonly T[]; value: T; onPick: (v: T) => void }) {
  return (
    <div className="tr-field">
      <span className="lbl tr-cap">{label}</span>
      <div className="tr-chips" role="group" aria-label={label}>
        {options.map((o) => <button key={o} type="button" className="chip-button" aria-pressed={o === value} onClick={() => onPick(o)}>{o}</button>)}
      </div>
    </div>
  );
}

function Money({ v }: { v: string | null }) {
  if (v === null) return <span>—</span>;
  return <b className={`num ${isNegative(v) ? "down" : Number(v) > 0 ? "up" : ""}`}>{formatMoney(v, { signed: true, cents: true })}</b>;
}

function Tile({ label, children, sub }: { label: string; children: ReactNode; sub?: string }) {
  return <div className="tr-tile"><span className="lbl tr-cap">{label}</span><b className="num tr-big">{children}</b>{sub && <span className="lbl">{sub}</span>}</div>;
}

const sideTag = (side: "long" | "short") => <span className={`side ${side === "long" ? "buy" : "short"}`}>{side === "long" ? "Long" : "Short"}</span>;
const dollars = (v: string | number | null | undefined) => (v === null || v === undefined ? "—" : `$${Number(v).toFixed(2)}`);

function PaperTiles({ a, auto }: { a: PaperView; auto: boolean }) {
  const ret = Number(a.start_balance) ? ((Number(a.equity) - Number(a.start_balance)) / Number(a.start_balance)) * 100 : 0;
  return (
    <div className="tr-tiles">
      <Tile label="Account value" sub={`${formatPct(ret.toFixed(2), { signed: true })} since start`}>{formatMoney(a.equity, { cents: true })}</Tile>
      <Tile label="Realized" sub={auto ? "Autopilot, closed trades" : "Closed practice trades"}><Money v={a.realized} /></Tile>
      <Tile label="Open P&L" sub={`${a.open.length} open`}><Money v={a.unrealized} /></Tile>
      <Tile label="Win rate" sub={`${a.stats.trades} closed`}>{a.stats.win_rate !== null ? `${Math.round(Number(a.stats.win_rate) * 100)}%` : "—"}</Tile>
      <Tile label="Expectancy" sub="Average R per trade">{a.stats.expectancy_r !== null ? `${Number(a.stats.expectancy_r) >= 0 ? "+" : "−"}${Math.abs(Number(a.stats.expectancy_r)).toFixed(2)}R` : "—"}</Tile>
    </div>
  );
}

function RealTiles({ live, group, whole, holdings }: { live: LiveState; group: AccountGroup | null; whole: boolean; holdings: number }) {
  const p = live.portfolio;
  const equity = group?.equity ?? p?.equity ?? null;
  const day = group?.day_change ?? p?.day_pnl ?? null;
  const dayPct = group?.day_pct ?? p?.day_pnl_pct ?? null;
  return (
    <div className="tr-tiles">
      <Tile label="Account value" sub={group ? `${group.count} ${group.count === 1 ? "account" : "accounts"}` : undefined}>{equity ? formatMoney(equity, { cents: true }) : "—"}</Tile>
      <Tile label="Today" sub={dayPct ? formatPct(dayPct, { signed: true }) : undefined}><Money v={day} /></Tile>
      <Tile label="Realized today" sub="Closed today"><Money v={group?.realized ?? p?.realized_today ?? null} /></Tile>
      <Tile label="Open P&L" sub="Unrealized"><Money v={group?.unrealized ?? p?.open_day_pnl ?? null} /></Tile>
      {whole ? <Tile label="Buying power">{p?.buying_power ? formatMoney(p.buying_power, { cents: true }) : "—"}</Tile> : <Tile label="Holdings" sub="Read only">{holdings}</Tile>}
    </div>
  );
}

function Row({ selected, onPick, symbol, left, right, sub }: { selected: boolean; onPick: () => void; symbol: string; left?: ReactNode; right?: ReactNode; sub?: ReactNode }) {
  return (
    <li>
      <button type="button" className={`tr-item${selected ? " sel" : ""}`} aria-pressed={selected} onClick={onPick}>
        <span><b>{symbol}</b> {left}{sub && <span className="lbl tr-sub">{sub}</span>}</span>
        <span>{right}</span>
      </button>
    </li>
  );
}

/** Closed trades inside the chosen span, newest day first. */
export function groupClosed(rows: PaperRow[], span: Span, now = new Date()): [string, PaperRow[]][] {
  const by = new Map<string, PaperRow[]>();
  for (const r of rows) {
    if (!r.closed_at) continue;
    const day = etDay(r.closed_at);
    if (daysAgo(day, now) > SPAN_DAYS[span]) continue;
    by.set(day, [...(by.get(day) ?? []), r]);
  }
  return [...by.entries()].sort((a, b) => (a[0] < b[0] ? 1 : -1));
}

type Fact = [label: string, value: ReactNode];
interface Selection { facts: Fact[]; why?: string; levels?: Levels; swing?: boolean; trade?: PaperRow }

function FactsCard({ s, extra }: { s: Selection; extra?: ReactNode }) {
  return (
    <section className="card tr-facts" aria-label="Facts">
      {s.facts.map(([label, value]) => <div key={label}><span className="lbl tr-cap">{label}</span><b>{value}</b></div>)}
      {s.why && <p className="tr-reason"><span className="lbl tr-cap">Why</span>{s.why}</p>}
      {extra}
    </section>
  );
}

export function Trade({ live }: { live: LiveState }) {
  const [mode, setMode] = useState<Mode>("auto");
  const [pane, setPane] = useState<Pane>("trades");
  const [kind, setKind] = useState<Kind>("All");
  const [span, setSpan] = useState<Span>("5 days");
  const [side, setSide] = useState<Side>("Both");
  const [top, setTop] = useState(true);
  const [symbol, setSymbol] = useState<string | null>(null);
  const [kindPill, setKindPill] = useState<Kind2>("all");
  const [pinned, setPinned] = useState(false); // a ticker you searched for stays open when the lists change
  const [nonce, setNonce] = useState(0);
  const longRef = useRef<HTMLHeadingElement>(null);
  const marketOpen = live.status?.market_open === true;

  const autopilot = usePoll<AutopilotView>("/api/autopilot", 15_000);
  const paper = usePoll<PaperView>(`/api/paper?n=${nonce}`, 15_000);
  const morning = usePoll<MorningView>(`/api/morning?n=${nonce}`, 5_000);
  const longterm = usePoll<LongTermView>("/api/longterm", 3_600_000);
  const watched = usePoll<string[]>(`/api/watchlist?n=${nonce}`, 30_000);
  const accounts = usePoll<AccountsView>("/api/accounts", 20_000);
  const kindOf = useMemo(() => new Map((accounts?.accounts ?? []).map((a) => [a.id, a.kind])), [accounts]);

  const account = mode === "auto" ? autopilot?.account ?? null : mode === "manual" ? paper : null;
  const reasons = useMemo(() => {
    const m = new Map<number, string>();
    for (const d of autopilot?.days ?? []) for (const r of d.results) if (r.trade_id !== undefined) m.set(r.trade_id, r.note);
    return m;
  }, [autopilot]);

  const kindFits = (style: string) => kind === "All" || (kind === "Day" && style === "day") || (kind === "Swing" && style === "swing");
  const sideFits = (isLong: boolean) => side === "Both" || (side === "Long") === isLong;
  const positions = (live.portfolio?.positions ?? []).filter((p) =>
    (kindPill === "all" || p.accounts.some((a) => kindOf.get(a) === kindPill)) && sideFits(!isNegative(p.qty)));
  const fits = (r: PaperRow) => kindFits(r.style) && sideFits(r.side === "long");
  const open = (account?.open ?? []).filter(fits);
  const closed = groupClosed((account?.closed ?? []).filter(fits), span);
  const base = useMemo(() => buildIdeas(morning, live.signals).filter((i) => i.side !== "watch"), [morning, live.signals]);
  const passed = useLiveTags(useMemo(() => base.slice(0, 5).map((i) => i.symbol), [base]), marketOpen);
  const ideas = useMemo(() => base.map((i) => (passed.has(i.symbol) ? { ...i, tag: true } : i)), [base, passed]);
  const dayNames = useMemo(() => ideas.filter((i) => i.style === "day").slice(0, 12).map((i) => i.symbol), [ideas]);
  const ranges = usePoll<Record<string, OpeningRange>>(marketOpen && dayNames.length ? `/api/opening-range?symbols=${dayNames.join(",")}` : "/api/opening-range", 60_000);
  const shown = ideas.filter((i) => kindFits(i.style) && sideFits(i.side === "buy")).slice(0, top ? 5 : 40);
  const picks = [...(longterm?.stocks ?? []), ...(longterm?.etfs ?? [])];
  const entries = useMemo(() => new Map<string, MorningEntry>([...(morning?.picks ?? []), ...(morning?.watchlist ?? [])].map((e) => [e.symbol, e])), [morning]);
  const watchList = useMemo(() => {
    const names = [...new Set([...(watched ?? []), ...(morning?.watchlist ?? []).map((e) => e.symbol)])];
    return names.map((s) => ({ symbol: s, entry: entries.get(s) ?? null }));
  }, [watched, morning, entries]);

  const visible = mode === "real" ? (pane === "trades" ? positions.map((p) => p.symbol) : [])
    : pane === "trades" ? [...open.map((r) => r.symbol), ...closed.flatMap(([, rows]) => rows.map((r) => r.symbol))]
    : pane === "watch" ? watchList.map((w) => w.symbol)
    : [...shown.map((i) => i.symbol), ...picks.slice(0, 4).map((p) => p.symbol)];
  const first = visible[0] ?? null;
  const inList = symbol !== null && visible.includes(symbol);
  useEffect(() => {
    if (symbol === null || (!pinned && !inList)) setSymbol(first);
  }, [first, inList, pinned, symbol]);
  const pick = (s: string) => { setSymbol(s); setPinned(false); };

  // what the selected symbol is: one of the trades, an idea, a long-term pick or a holding
  const trade = pane === "trades" && mode !== "real" ? [...(account?.open ?? []), ...(account?.closed ?? [])].find((r) => r.symbol === symbol) ?? null : null;
  const entry = symbol ? entries.get(symbol) ?? null : null;
  const long = symbol ? picks.find((p) => p.symbol === symbol) ?? null : null;
  const holding = symbol && mode === "real" ? (live.portfolio?.positions ?? []).find((p) => p.symbol === symbol) ?? null : null;
  const group = accounts ? accounts[kindPill === "all" ? "all" : kindPill] : null;

  const closeNow = async (id: number) => {
    await sendJson("POST", `/api/paper/${id}/close`);
    setNonce((n) => n + 1);
  };

  const selection: Selection | null = (() => {
    if (trade) {
      const n = (v: string) => Number(v);
      return {
        trade, swing: trade.style === "swing", why: mode === "auto" ? reasons.get(trade.id) : undefined,
        levels: { entry: n(trade.entry), stop: n(trade.stop), target: n(trade.target), entryAt: trade.opened_at },
        facts: [
          ["Direction", <>{sideTag(trade.side)} {trade.style === "swing" ? "Swing" : "Day"}</>],
          ["Shares", trade.qty], ["Entry", dollars(trade.entry)], ["Stop", dollars(trade.stop)], ["Target", dollars(trade.target)],
          [trade.exit_price ? "Exit" : "Now", dollars(trade.exit_price ?? trade.price)],
          ["Opened", `${etDay(trade.opened_at).slice(5)} ${etTime(trade.opened_at)}`],
          ["Closed", trade.closed_at ? `${etDay(trade.closed_at).slice(5)} ${etTime(trade.closed_at)}` : "Open"],
          ["Result", <><Money v={trade.pnl} /> {trade.r_multiple !== null && <span className="lbl">{Number(trade.r_multiple) >= 0 ? "+" : "−"}{Math.abs(Number(trade.r_multiple)).toFixed(2)}R</span>}</>],
        ],
      };
    }
    if (holding) {
      return { facts: [["Shares", Number(holding.qty)], ["Price", holding.price ? dollars(holding.price) : "—"], ["Value", holding.market_value ? formatMoney(holding.market_value, { cents: true }) : "—"],
        ["Today", <Money v={holding.day_pnl} />], ["Total", <Money v={holding.total_pnl} />], ["Accounts", holding.accounts.join(", ")]] };
    }
    if (long && !entry?.plan) {
      const p = long.plan;
      return {
        swing: true, why: long.facts.slice(0, 3).join(" · "),
        levels: { entry: Number(p.entry_high), stop: Number(p.review_below), target: p.target ? Number(p.target) : null },
        facts: [["Kind", "Long-term, buy and hold"], ["Status", STATUS_WORD[p.status]], ["Entry zone", `$${Number(p.entry_low).toFixed(0)} to $${Number(p.entry_high).toFixed(0)}`],
          ["Re-check below", `$${Number(p.review_below).toFixed(0)}`], ["Target", p.target ? `$${Number(p.target).toFixed(0)}` : "—"],
          ["Time to target", p.target ? timeText(p.time).text : "—"], ["Quality score", long.score]],
      };
    }
    if (entry) {
      const pl = entry.plan;
      return {
        swing: entry.style === "swing", why: entry.why.slice(0, 2).join(" · "),
        levels: pl && entry.side !== "watch" ? { entry: Number(pl.entry), stop: Number(pl.stop), target: Number(pl.target) } : undefined,
        facts: [
          ["Direction", entry.side === "watch" ? "Watch" : <>{sideTag(entry.side === "buy" ? "long" : "short")} {entry.setup === "bounce_short" ? "Bounce" : entry.style === "swing" ? "Swing" : "Day"}</>],
          ...(pl ? ([["Entry", dollars(pl.entry)], ["Stop", dollars(pl.stop)], ["Target", dollars(pl.target)], ["Risk", `${pl.risk_pct}%`], ["Reward to risk", pl.reward_risk], ["Hold", pl.hold]] as Fact[]) : []),
          ["Conviction", entry.conviction], ["News lean", entry.news_lean],
        ],
      };
    }
    return null;
  })();

  const actions = (a: MorningEntry | null): ReactNode => {
    if (mode === "real") return <p className="lbl">Read only. Nothing here places a real order.</p>;
    if (mode === "auto") return <p className="lbl">Autopilot places and closes these. To try an idea yourself, use Manual practice.</p>;
    if (trade) return trade.state === "open" ? <button type="button" className="btn btn-sm" onClick={() => closeNow(trade.id)}>Close this practice trade</button> : null;
    if (a?.plan && a.side !== "watch") {
      return <PracticeButton symbol={a.symbol} side={a.side === "buy" ? "long" : "short"} style={a.style} stop={a.plan.stop} target={a.plan.target} source="search" askShares={{ entry: Number(a.plan.entry) }} />;
    }
    return <p className="lbl">No plan for this one. Pick a Buy or Sell idea to practice it.</p>;
  };

  const tradeList = mode === "real" ? (
    <section className="card tr-list" aria-label="Holdings">
      <h3 className="tr-day">Holdings now</h3>
      {positions.length === 0 && <p className="lbl">{(live.portfolio?.positions ?? []).length === 0 ? "No holdings yet. If Robinhood needs reconnecting, the banner above says how." : "No holdings match these filters."}</p>}
      <ul className="plain">
        {positions.map((p) => (
          <Row key={p.symbol} symbol={p.symbol} selected={symbol === p.symbol} onPick={() => pick(p.symbol)}
            left={isNegative(p.qty) ? <span className="side short">Short</span> : undefined}
            sub={`${Number(p.qty)} shares${p.market_value ? ` · ${formatMoney(p.market_value, { cents: false })}` : ""}`}
            right={<span className="tr-right"><Money v={p.total_pnl} /><span className="lbl">Today <Money v={p.day_pnl} /></span></span>} />
        ))}
      </ul>
    </section>
  ) : (
    <section className="card tr-list" aria-label="Trades">
      {!account && <p className="lbl">Loading…</p>}
      {account && open.length === 0 && closed.length === 0 && <p className="lbl">{mode === "auto" ? "No Autopilot trades match this filter." : "No practice trades match this filter. Pick an idea under Suggestions and place a practice order."}</p>}
      {open.length > 0 && <><h3 className="tr-day">Open now</h3><ul className="plain">{open.map((r) => (
        <Row key={r.id} symbol={r.symbol} selected={symbol === r.symbol} onPick={() => pick(r.symbol)} left={<>{sideTag(r.side)} <span className="lbl">{r.style === "swing" ? "Swing" : "Day"}</span></>}
          sub={`Opened ${etDay(r.opened_at).slice(5)} ${etTime(r.opened_at)}`} right={<Money v={r.pnl} />} />
      ))}</ul></>}
      {closed.map(([day, rows]) => (
        <div key={day}><h3 className="tr-day">{dayHeading(day)}</h3><ul className="plain">{rows.map((r) => (
          <Row key={r.id} symbol={r.symbol} selected={symbol === r.symbol} onPick={() => pick(r.symbol)} left={<>{sideTag(r.side)} <span className="lbl">{r.style === "swing" ? "Swing" : "Day"}</span></>}
            sub={`${etTime(r.opened_at)} to ${etTime(r.closed_at)} · ${END[r.state]}`} right={<Money v={r.pnl} />} />
        ))}</ul></div>
      ))}
    </section>
  );

  const suggestions = (
    <section className="card tr-list" aria-label="Suggestions">
      <div className="tr-chips">
        {(["Both", "Long", "Short"] as Side[]).map((s) => <button key={s} type="button" className="chip-button" aria-pressed={side === s} onClick={() => setSide(s)}>{s === "Both" ? "All" : s === "Long" ? "Buy" : "Sell"}</button>)}
        <button type="button" className="chip-button" aria-pressed={top} onClick={() => setTop(!top)}>Top 5</button>
        <button type="button" className="chip-button" onClick={() => longRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })}>Long-term ↓</button>
      </div>
      {morning === null && <p className="lbl">Loading…</p>}
      {morning && shown.length === 0 && <p className="lbl">{morning.building ? "Building today's list. The first time takes a minute or two." : "Nothing matches this filter."}</p>}
      <ul className="plain">{shown.map((i) => (
        <Row key={i.symbol} symbol={i.symbol} selected={symbol === i.symbol} onPick={() => pick(i.symbol)}
          left={<><span className={`side ${i.side}`}>{i.side === "buy" ? "Buy" : "Short"}</span> <span className="lbl">{i.bounce ? "Bounce" : i.style === "swing" ? "Swing" : "Day"}</span></>}
          sub={[i.tag ? "Passed Trade now rules" : null, ranges?.[i.symbol] ? rangeText(ranges[i.symbol]) : null, `Conviction ${i.conviction}`].filter(Boolean).join(" · ")}
          right={i.change !== null ? <b className={`num ${isNegative(i.change) ? "down" : "up"}`}>{formatPct(i.change, { signed: true })}</b> : null} />
      ))}</ul>
      {picks.length > 0 && (
        <>
          <h3 className="tr-day" ref={longRef} id="long-term">Long-term to buy and hold</h3>
          <ul className="plain">{picks.slice(0, 10).map((p) => (
            <Row key={p.symbol} symbol={p.symbol} selected={symbol === p.symbol} onPick={() => pick(p.symbol)} left={<span className="lbl">{longterm?.etfs.includes(p) ? "ETF" : "Stock"}</span>}
              sub={longSub(p)} right={<span title="Quality score out of 100"><b className="num up">{p.score}</b></span>} />
          ))}</ul>
        </>
      )}
    </section>
  );

  const watchPane = (
    <section className="card tr-list" aria-label="Watchlist">
      {watched === null && <p className="lbl">Loading…</p>}
      {watched !== null && watchList.length === 0 && <p className="lbl">Nothing on your watchlist. Search a ticker and press Watch.</p>}
      <ul className="plain">{watchList.map(({ symbol: s, entry: e }) => (
        <Row key={s} symbol={s} selected={symbol === s} onPick={() => pick(s)}
          left={e && e.side !== "watch" ? <><span className={`side ${e.side}`}>{e.side === "buy" ? "Buy" : "Short"}</span> <span className="lbl">{e.style === "swing" ? "Swing" : "Day"}</span></> : undefined}
          sub={e ? `Conviction ${e.conviction}` : "Analysed in tomorrow's morning list"}
          right={e ? <b className={`num ${isNegative(e.change_pct) ? "down" : "up"}`}>{formatPct(e.change_pct, { signed: true })}</b> : null} />
      ))}</ul>
    </section>
  );

  const PANES: { id: Pane; label: string }[] = mode === "real"
    ? [{ id: "trades", label: "Holdings" }, { id: "perf", label: "Performance" }, { id: "calendar", label: "Calendar" }, { id: "harvest", label: "Tax-loss" }]
    : [{ id: "trades", label: "Trades" }, { id: "ideas", label: "Suggestions" }, { id: "watch", label: "Watchlist" }];
  const realPane = pane === "perf" ? <PerformanceChart />
    : pane === "calendar" ? <DayCalendar view={accounts} title="Realized gains by day" />
    : pane === "harvest" ? <HarvestPanel inline onClose={() => {}} onOpen={(s) => { setPane("trades"); setSymbol(s); setPinned(true); }} />
    : tradeList;

  return (
    <main className="page" id="main">
      <div className="tr-top">
        <div className="tr-left">
          <div className="seg" role="group" aria-label="Mode">
            {MODES.map((m) => <button key={m.id} type="button" className="seg-btn" aria-pressed={mode === m.id} onClick={() => { setMode(m.id); setPinned(false); setPane("trades"); }}>{m.label}</button>)}
          </div>
          <MarketPulse />
        </div>
        <div className="tr-search"><TickerSearch onOpen={(s) => { setSymbol(s); setPinned(true); }} /></div>
      </div>
      {mode === "real" && <p className="lbl tr-note">Your Robinhood accounts, read only. Live trading isn't built, so nothing here places a real order.</p>}
      {mode === "auto" && autopilot?.unavailable && <p className="note down" role="alert">{autopilot.unavailable}</p>}

      <div className="card tr-bar">
        {mode === "real" ? (
          <div className="tr-field">
            <span className="lbl tr-cap">Accounts</span>
            <div className="tr-chips" role="group" aria-label="Accounts">
              {([["all", "All"], ["day", "Day trading"], ["regular", "Regular"]] as [Kind2, string][]).map(([id, label]) => (
                <button key={id} type="button" className="chip-button" aria-pressed={kindPill === id} onClick={() => setKindPill(id)}>{label}</button>
              ))}
            </div>
          </div>
        ) : (
          <>
            <Chips label="Type" options={["All", "Day", "Swing"] as const} value={kind} onPick={setKind} />
            <Chips label="Timeline" options={["Today", "5 days", "30 days"] as const} value={span} onPick={setSpan} />
          </>
        )}
        <Chips label="Side" options={["Both", "Long", "Short"] as const} value={side} onPick={setSide} />
      </div>

      {mode === "real" ? <RealTiles live={live} group={group} whole={kindPill === "all"} holdings={positions.length} /> : account ? <PaperTiles a={account} auto={mode === "auto"} /> : <p className="lbl">Loading…</p>}

      <div className="tr-split">
        <div>
          <div className="seg tr-pane" role="group" aria-label="List">
            {PANES.map((p) => <button key={p.id} type="button" className="seg-btn" aria-pressed={pane === p.id} onClick={() => { setPane(p.id); setPinned(false); }}>{p.label}</button>)}
          </div>
          {mode === "real" ? realPane : pane === "trades" ? tradeList : pane === "ideas" ? suggestions : watchPane}
        </div>
        <div className="tr-details">
          {!symbol && <p className="card lbl">Pick a trade or idea to see its chart and details here.</p>}
          {symbol && selection && <FactsCard s={selection} />}
          {symbol && <SymbolDetails key={symbol} symbol={symbol} levels={selection?.levels} swing={selection?.swing} actions={actions} onChange={() => setNonce((n) => n + 1)} />}
        </div>
      </div>
    </main>
  );
}
