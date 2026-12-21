import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiError, sendJson, usePoll } from "../api/client";
import type { AccountRow, AccountsView, AutopilotView, LiveState, LongTermPick, LongTermView, MorningEntry, MorningView, PaperRow, PaperView, RealTrade, RealTradesView } from "../api/types";
import { AccountPicker, accountName } from "../components/AccountPicker";
import { buildIdeas, useLiveTags, type OpeningRange } from "../components/Contenders";
import { DayCalendar } from "../components/DayCalendar";
import { HarvestPanel } from "../components/HarvestPanel";
import { PerformanceChart } from "../components/PerformanceChart";
import { PositionStrip } from "../components/PositionStrip";
import { timeText } from "../components/LongTermPicks";
import { PracticeButton } from "../components/PracticeButton";
import { QuickPractice } from "../components/QuickPractice";
import type { Levels } from "../components/PriceChart";
import { Select } from "../components/Select";
import { SymbolDetails } from "../components/SymbolDetails";
import { TickerSearch } from "../components/TickerSearch";
import { formatMoney, formatPct, isNegative } from "../lib/format";
import { PICK_WORDS, pickStatus } from "../lib/pickStatus";
import { dayHeading, daysAgo, etDay, etTime } from "../lib/when";

type Mode = "auto" | "manual" | "real";
type Pane = "trades" | "ideas" | "holdings" | "perf" | "calendar" | "harvest";
type Status = "All" | "Open" | "Closed";
const PICK_KEY = "mytrader.realAccounts";
type Kind = "All" | "Day" | "Swing";
type Span = "Today" | "5 days" | "30 days";
type Side = "Both" | "Long" | "Short";

const MODES: { id: Mode; label: string }[] = [
  { id: "auto", label: "Auto practice" },
  { id: "manual", label: "Manual practice" },
  { id: "real", label: "Real accounts" },
];
const END: Record<string, string> = { open: "Open", target: "Hit target", stop: "Stopped out", timeout: "Timed out", manual: "Closed early", override: "Sold by you" };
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

function Money({ v }: { v: string | null }) {
  if (v === null) return <span>—</span>;
  return <b className={`num ${isNegative(v) ? "down" : Number(v) > 0 ? "up" : ""}`}>{formatMoney(v, { signed: true, cents: true })}</b>;
}

function Tile({ label, children, sub }: { label: string; children: ReactNode; sub?: string }) {
  return <div className="tr-tile"><span className="lbl tr-cap">{label}</span><div className="tr-val"><b className="num tr-big">{children}</b>{sub && <span className="lbl">{sub}</span>}</div></div>;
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

function RealTiles({ rows, holdings }: { rows: AccountRow[]; holdings: number }) {
  const sum = (f: "day_change" | "realized" | "unrealized") => {
    const v = rows.map((r) => r[f]).filter((x): x is string => x !== null);
    return v.length ? v.reduce((t, x) => t + Number(x), 0).toFixed(2) : null;
  };
  const equity = rows.reduce((t, r) => t + Number(r.equity), 0);
  const day = sum("day_change");
  const before = equity - Number(day ?? 0);
  const dayPct = day !== null && before ? ((Number(day) / before) * 100).toFixed(2) : null;
  return (
    <div className="tr-tiles">
      <Tile label="Account value" sub={`${rows.length} ${rows.length === 1 ? "account" : "accounts"}`}>{rows.length ? formatMoney(equity.toFixed(2), { cents: true }) : "—"}</Tile>
      <Tile label="Today" sub={dayPct ? formatPct(dayPct, { signed: true }) : undefined}><Money v={day} /></Tile>
      <Tile label="Realized today" sub="Closed today"><Money v={sum("realized")} /></Tile>
      <Tile label="Open P&L" sub="Unrealized"><Money v={sum("unrealized")} /></Tile>
      <Tile label="Holdings" sub="Read only">{holdings}</Tile>
    </div>
  );
}

function Row({ selected, onPick, symbol, left, right, sub, action }: { selected: boolean; onPick: () => void; symbol: string; left?: ReactNode; right?: ReactNode; sub?: ReactNode; action?: ReactNode }) {
  return (
    <li className={action ? "tr-li-act" : undefined}>
      <button type="button" className={`tr-item${selected ? " sel" : ""}`} aria-pressed={selected} onClick={onPick}>
        <span><b>{symbol}</b> {left}{sub && <span className="lbl tr-sub">{sub}</span>}</span>
        <span>{right}</span>
      </button>
      {action}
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

/** How many long-term picks the list shows. The pane's "is it still in the list" check must count the same ones,
 *  or picking one past the check snaps the pane back to the first idea. */
const LONG_SHOWN = 10;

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

/** A pane taller than the window sticks by its bottom edge instead of its top, so all of it can be reached
 *  without the pane scrolling on its own: it moves with the page until its end shows, then stays. */
function useStickyTop(): [React.RefObject<HTMLDivElement>, number] {
  const ref = useRef<HTMLDivElement>(null);
  const [top, setTop] = useState(8);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setTop(Math.min(8, Math.round(window.innerHeight - el.offsetHeight - 8)));
    measure();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    observer?.observe(el);
    window.addEventListener("resize", measure);
    return () => { observer?.disconnect(); window.removeEventListener("resize", measure); };
  });
  return [ref, top];
}

export function Trade({ live, moversOpen = false, onMovers, open: openSymbol = null, onPopOut, popped = [] }: { live: LiveState; moversOpen?: boolean; onMovers?: () => void; open?: { symbol: string; n: number } | null; onPopOut?: (symbol: string, levels?: Levels, swing?: boolean) => void; popped?: string[] }) {
  const [detailsRef, stickTop] = useStickyTop();
  const [mode, setMode] = useState<Mode>("auto");
  const [pane, setPane] = useState<Pane>("trades");
  const [kind, setKind] = useState<Kind>("All");
  const [span, setSpan] = useState<Span>("5 days");
  const [side, setSide] = useState<Side>("Both");
  const [top, setTop] = useState(true);
  const [symbol, setSymbol] = useState<string | null>(null);
  const [status, setStatus] = useState<Status>("All");
  const [picked, setPicked] = useState<Set<string> | null>(() => {
    try { const raw = localStorage.getItem(PICK_KEY); return raw ? new Set<string>(JSON.parse(raw)) : null; } catch { return null; }
  });
  const [realId, setRealId] = useState<string | null>(null);
  const [wlOpen, setWlOpen] = useState(false);
  const wlRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (openSymbol) { setSymbol(openSymbol.symbol); setPinned(true); setRealId(null); }
  }, [openSymbol]);
  const [hideDone, setHideDone] = useState(true);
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
  const realTrades = usePoll<RealTradesView>(mode === "real" ? "/api/real/trades" : null, 120_000);
  const acctList = useMemo(() => accounts?.accounts ?? [], [accounts]);
  const acctNames = useMemo(() => new Map(acctList.map((a) => [a.id, accountName(a)])), [acctList]);
  // the accounts shown: what you picked, else your Day accounts (or all of them when none is marked Day)
  const chosen = useMemo(() => {
    if (picked) return picked;
    const day = acctList.filter((a) => a.kind === "day").map((a) => a.id);
    return new Set(day.length ? day : acctList.map((a) => a.id));
  }, [picked, acctList]);
  // until the account list arrives nothing is filtered out
  const inScope = useCallback((id: string) => acctList.length === 0 || chosen.has(id), [acctList, chosen]);
  const savePick = (next: Set<string> | null) => {
    setPicked(next);
    try { if (next) localStorage.setItem(PICK_KEY, JSON.stringify([...next])); else localStorage.removeItem(PICK_KEY); } catch { /* the choice just won't be remembered */ }
  };
  const toggleAccount = (id: string) => { const next = new Set(chosen); if (next.has(id)) next.delete(id); else next.add(id); savePick(next); };

  const account = mode === "auto" ? autopilot?.account ?? null : mode === "manual" ? paper : null;
  const reasons = useMemo(() => {
    const m = new Map<number, string>();
    for (const d of autopilot?.days ?? []) for (const r of d.results) if (r.trade_id !== undefined) m.set(r.trade_id, r.note);
    return m;
  }, [autopilot]);

  const kindFits = (style: string) => kind === "All" || (kind === "Day" && style === "day") || (kind === "Swing" && style === "swing");
  const sideFits = (isLong: boolean) => side === "Both" || (side === "Long") === isLong;
  // real holdings: only the lots in the accounts you picked, so a stock held in two accounts shows just that share
  const held = useMemo(() => (live.portfolio?.positions ?? []).flatMap((p) => {
    const lots = p.by_account?.filter((l) => inScope(l.account));
    if (lots ? lots.length === 0 : !p.accounts.some(inScope)) return [];
    const qty = lots ? lots.reduce((t, l) => t + Number(l.qty), 0) : Number(p.qty);
    const total = (f: "market_value" | "day_pnl" | "total_pnl") => (lots ? (lots.some((l) => l[f] === null) ? null : lots.reduce((t, l) => t + Number(l[f]), 0).toFixed(2)) : p[f]);
    const where = (lots ? lots.map((l) => l.account) : p.accounts).map((a) => acctNames.get(a) ?? `Account ${a.slice(-4)}`).join(" + ");
    return [{ symbol: p.symbol, qty, price: p.price, value: total("market_value"), day: total("day_pnl"), total: total("total_pnl"), where }];
  }), [live.portfolio, inScope, acctNames]);
  const heldShown = held.filter((h) => sideFits(h.qty >= 0));
  const fits = (r: PaperRow) => kindFits(r.style) && sideFits(r.side === "long");
  const open = status === "Closed" ? [] : (account?.open ?? []).filter(fits);
  const closed = status === "Open" ? [] : groupClosed((account?.closed ?? []).filter(fits), span);
  const realClosed = useMemo(() => {
    if (status === "Open") return [] as [string, RealTrade[]][];
    const by = new Map<string, RealTrade[]>();
    for (const t of realTrades?.trades ?? []) {
      const day = etDay(t.closed_at);
      if (!inScope(t.account) || !sideFits(t.side === "long") || daysAgo(day, new Date()) > SPAN_DAYS[span]) continue;
      by.set(day, [...(by.get(day) ?? []), t]);
    }
    return [...by.entries()].sort((x, y) => (x[0] < y[0] ? 1 : -1));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [realTrades, inScope, side, span, status]);
  const base = useMemo(() => buildIdeas(morning, live.signals).filter((i) => i.side !== "watch"), [morning, live.signals]);
  const passed = useLiveTags(useMemo(() => base.slice(0, 5).map((i) => i.symbol), [base]), marketOpen);
  const ideas = useMemo(() => base.map((i) => (passed.has(i.symbol) ? { ...i, tag: true } : i)), [base, passed]);
  const dayNames = useMemo(() => ideas.filter((i) => i.style === "day").slice(0, 12).map((i) => i.symbol), [ideas]);
  const ranges = usePoll<Record<string, OpeningRange>>(marketOpen && dayNames.length ? `/api/opening-range?symbols=${dayNames.join(",")}` : "/api/opening-range", 60_000);
  // the picks come from the last close, so check each against the live price and today's move
  const quoted = usePoll<Record<string, { price: string; change_pct: string | null }>>(ideas.length ? `/api/quotes?symbols=${[...new Set([...ideas.map((i) => i.symbol), ...(morning?.watchlist ?? []).map((e) => e.symbol)])].slice(0, 40).join(",")}` : null, 15_000);
  const planOf = useMemo(() => new Map([...(morning?.picks ?? []), ...(morning?.watchlist ?? [])].map((e) => [e.symbol, e.plan] as const)), [morning]);
  const rated = useMemo(() => ideas.map((i) => ({ ...i, now: quoted?.[i.symbol] ?? null, status: pickStatus(i.side === "buy" ? "buy" : "short", planOf.get(i.symbol), quoted?.[i.symbol]?.price) })), [ideas, quoted, planOf]);
  const done = rated.filter((i) => i.status === "stopped" || i.status === "target").length;
  const shown = rated.filter((i) => sideFits(i.side === "buy") && !(hideDone && (i.status === "stopped" || i.status === "target"))).slice(0, top ? 5 : 40);
  const picks = [...(longterm?.stocks ?? []), ...(longterm?.etfs ?? [])];
  const entries = useMemo(() => new Map<string, MorningEntry>([...(morning?.picks ?? []), ...(morning?.watchlist ?? [])].map((e) => [e.symbol, e])), [morning]);
  const watchList = useMemo(() => {
    const names = [...new Set([...(watched ?? []), ...(morning?.watchlist ?? []).map((e) => e.symbol)])];
    return names.map((s) => ({ symbol: s, entry: entries.get(s) ?? null }));
  }, [watched, morning, entries]);

  const visible = mode === "real" ? (pane === "trades" ? [...(status === "Closed" ? [] : heldShown.map((h) => h.symbol)), ...realClosed.flatMap(([, rows]) => rows.map((t) => t.symbol))] : held.map((h) => h.symbol))
    : pane === "trades" ? [...open.map((r) => r.symbol), ...closed.flatMap(([, rows]) => rows.map((r) => r.symbol))]
    : [...shown.map((i) => i.symbol), ...picks.slice(0, LONG_SHOWN).map((p) => p.symbol)];
  const first = visible[0] ?? null;
  const inList = symbol !== null && visible.includes(symbol);
  useEffect(() => {
    if (symbol === null || (!pinned && !inList)) setSymbol(first);
  }, [first, inList, pinned, symbol]);
  useEffect(() => {
    if (!wlOpen) return;
    const away = (e: MouseEvent) => { if (!wlRef.current?.contains(e.target as Node)) setWlOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setWlOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [wlOpen]);
  const pick = (s: string) => { setSymbol(s); setPinned(false); setRealId(null); };

  // what the selected symbol is: one of the trades, an idea, a long-term pick or a holding
  const trade = pane === "trades" && mode !== "real" ? [...(account?.open ?? []), ...(account?.closed ?? [])].find((r) => r.symbol === symbol) ?? null : null;
  const entry = symbol ? entries.get(symbol) ?? null : null;
  const long = symbol ? picks.find((p) => p.symbol === symbol) ?? null : null;
  const realTrade = mode === "real" && realId ? (realTrades?.trades ?? []).find((t) => t.id === realId) ?? null : null;
  const holding = symbol && mode === "real" && !realTrade ? held.find((h) => h.symbol === symbol) ?? null : null;

  const [practiceNote, setPracticeNote] = useState<string | null>(null);
  const closeNow = async (id: number) => {
    await sendJson("POST", `/api/paper/${id}/close`);
    setNonce((n) => n + 1);
  };
  // your own sale or reset is an override: it is kept out of what the strategy and post-mortem learn from
  const sell = async (r: PaperRow) => {
    if (!window.confirm(`Sell ${r.qty} ${r.symbol} at the live price? It counts as your own override, not as a result of the idea or strategy.`)) return;
    setPracticeNote(null);
    try {
      await closeNow(r.id);
      setPracticeNote(`Sold ${r.symbol}. It is marked as your override.`);
    } catch (e) {
      setPracticeNote(e instanceof ApiError ? e.messages.join(" ") : `Couldn't sell ${r.symbol}. Try again.`);
    }
  };
  const resetPractice = async () => {
    const base = paper ? formatMoney(paper.start_balance, { cents: false }) : "its base value";
    if (!window.confirm(`Sell every open practice trade at the live price and reset the account to ${base}? This clears the practice history. It counts as your own override, not as a result of any strategy.`)) return;
    setPracticeNote(null);
    try {
      await sendJson("POST", "/api/paper/reset");
      setPinned(false);
      setNonce((n) => n + 1);
      setPracticeNote(`Everything was sold and the account is back to ${base}.`);
    } catch (e) {
      setPracticeNote(e instanceof ApiError ? e.messages.join(" ") : "Couldn't reset the account. Try again.");
    }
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
    if (realTrade) {
      return {
        facts: [
          ["Direction", sideTag(realTrade.side)], ["Shares", Number(realTrade.qty)], ["Entry", dollars(realTrade.entry)], ["Exit", dollars(realTrade.exit)],
          ["Closed", `${etDay(realTrade.closed_at).slice(5)} ${etTime(realTrade.closed_at)}`],
          ["Result", <><Money v={realTrade.pnl} /> {realTrade.pnl_pct && <span className="lbl">{formatPct(realTrade.pnl_pct, { signed: true })}</span>}</>],
          ["Account", acctNames.get(realTrade.account) ?? realTrade.account],
        ],
      };
    }
    if (holding) {
      return { facts: [["Status", "Open"], ["Direction", sideTag(holding.qty < 0 ? "short" : "long")], ["Shares", Math.abs(holding.qty)], ["Price", holding.price ? dollars(holding.price) : "—"], ["Value", holding.value ? formatMoney(holding.value, { cents: true }) : "—"],
        ["Today", <Money v={holding.day} />], ["Total", <Money v={holding.total} />], ["Accounts", holding.where]] };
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
          ...(quoted?.[entry.symbol] ? ([["Now", <>{dollars(quoted[entry.symbol].price)}{(() => { const st = entry.side === "watch" ? null : pickStatus(entry.side, pl, quoted[entry.symbol].price); return st && st !== "fresh" ? <span className={`pick-flag ${st}`}>{PICK_WORDS[st]}</span> : null; })()}</>]] as Fact[]) : []),
          ...(pl ? ([["Planned entry (last close)", dollars(pl.entry)], ["Stop", dollars(pl.stop)], ["Target", dollars(pl.target)], ["Risk", `${pl.risk_pct}%`], ["Reward to risk", pl.reward_risk], ["Hold", pl.hold]] as Fact[]) : []),
          ["Conviction", entry.conviction], ["News lean", entry.news_lean],
        ],
      };
    }
    return null;
  })();

  const actions = (a: MorningEntry | null): ReactNode => {
    if (mode === "real") return <p className="lbl">Read only. Nothing here places a real order.</p>;
    if (mode === "auto") return <p className="lbl">Autopilot places and closes these. To try an idea yourself, use Manual practice.</p>;
    // a closed trade in this stock must not hide the order; an open one gets its Close button above the order
    const closeBtn = trade && trade.state === "open" ? <button type="button" className="btn btn-sm" onClick={() => closeNow(trade.id)}>Close this practice trade</button> : null;
    const order = a?.plan && a.side !== "watch"
      ? <PracticeButton symbol={a.symbol} side={a.side === "buy" ? "long" : "short"} style={a.style} stop={a.plan.stop} target={a.plan.target} source="search" askShares={{ entry: Number(a.plan.entry) }} />
      : symbol ? <QuickPractice symbol={symbol} /> : null;
    return <>{closeBtn}{order}</>;
  };

  const heldRow = (h: (typeof held)[number]) => (
    <Row key={h.symbol} symbol={h.symbol} selected={symbol === h.symbol && !realId} onPick={() => pick(h.symbol)}
      left={<>{sideTag(h.qty < 0 ? "short" : "long")} <span className="lbl">Open</span></>}
      sub={`${Math.abs(h.qty)} shares${h.value ? ` · ${formatMoney(h.value, { cents: false })}` : ""} · ${h.where}`}
      right={<span className="tr-right"><Money v={h.total} /><span className="lbl">Today <Money v={h.day} /></span></span>} />
  );
  const noHoldings = (live.portfolio?.positions ?? []).length === 0 ? "No holdings yet. If Robinhood needs reconnecting, the banner above says how." : "No holdings in these accounts.";
  const holdingsList = (
    <section className="card tr-list" aria-label="Holdings">
      <h3 className="tr-day">Holdings now</h3>
      {held.length === 0 && <p className="lbl">{noHoldings}</p>}
      <ul className="plain">{held.map(heldRow)}</ul>
    </section>
  );
  const realList = (
    <section className="card tr-list" aria-label="Trades">
      {realTrades?.error && <p className="lbl">{realTrades.error}</p>}
      {realTrades && !realTrades.available && <p className="lbl">Closed trades aren't available in demo mode.</p>}
      {heldShown.length === 0 && realClosed.length === 0 && <p className="lbl">{realTrades === null ? "Loading…" : "No trades match these filters."}</p>}
      {status !== "Closed" && heldShown.length > 0 && <><h3 className="tr-day">Open now</h3><ul className="plain">{heldShown.map(heldRow)}</ul></>}
      {realClosed.map(([day, rows]) => (
        <div key={day}><h3 className="tr-day">{dayHeading(day)}</h3><ul className="plain">{rows.map((t) => (
          <Row key={t.id} symbol={t.symbol} selected={realId === t.id} onPick={() => { pick(t.symbol); setRealId(t.id); }}
            left={<>{sideTag(t.side)} <span className="lbl">Closed</span></>}
            sub={`${Number(t.qty)} shares · ${dollars(t.entry)} to ${dollars(t.exit)} · ${acctNames.get(t.account) ?? t.account}`}
            right={<span className="tr-right"><Money v={t.pnl} />{t.pnl_pct && <span className="lbl">{formatPct(t.pnl_pct, { signed: true })}</span>}</span>} />
        ))}</ul></div>
      ))}
    </section>
  );
  const tradeList = mode === "real" ? realList : (
    <section className="card tr-list" aria-label="Trades">
      {!account && <p className="lbl">Loading…</p>}
      {account && open.length === 0 && closed.length === 0 && <p className="lbl">{mode === "auto" ? "No Autopilot trades match this filter." : "No practice trades match this filter. Pick an idea under Suggestions and place a practice order."}</p>}
      {open.length > 0 && <><h3 className="tr-day">Open now</h3><ul className="plain">{open.map((r) => (
        <Row key={r.id} symbol={r.symbol} selected={symbol === r.symbol} onPick={() => pick(r.symbol)} left={<>{sideTag(r.side)} <span className="lbl">{r.style === "swing" ? "Swing" : "Day"} · Open</span></>}
          sub={`Opened ${etDay(r.opened_at).slice(5)} ${etTime(r.opened_at)}`} right={<Money v={r.pnl} />}
          action={mode === "manual" ? <button type="button" className="btn btn-sm tr-sell" aria-label={`Sell ${r.symbol}`} onClick={() => sell(r)}>Sell</button> : undefined} />
      ))}</ul></>}
      {closed.map(([day, rows]) => (
        <div key={day}><h3 className="tr-day">{dayHeading(day)}</h3><ul className="plain">{rows.map((r) => (
          <Row key={r.id} symbol={r.symbol} selected={symbol === r.symbol} onPick={() => pick(r.symbol)} left={<>{sideTag(r.side)} <span className="lbl">{r.style === "swing" ? "Swing" : "Day"} · Closed</span></>}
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
        <button type="button" className="chip-button" aria-pressed={hideDone} onClick={() => setHideDone(!hideDone)} title="Hide picks whose price already hit the stop or the target">Hide used{done ? ` · ${done}` : ""}</button>
        <button type="button" className="chip-button" onClick={() => longRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })}>Long-term ↓</button>
      </div>
      <p className="lbl tr-asof">Picks and levels come from the last close. The price and today's move are live.</p>
      {morning === null && <p className="lbl">Loading…</p>}
      {morning && shown.length === 0 && <p className="lbl">{morning.building ? "Building today's list. The first time takes a minute or two." : "Nothing matches this filter."}</p>}
      <ul className="plain">{shown.map((i) => (
        <Row key={i.symbol} symbol={i.symbol} selected={symbol === i.symbol} onPick={() => pick(i.symbol)}
          left={<><span className={`side ${i.side}`}>{i.side === "buy" ? "Buy" : "Short"}</span> <span className="lbl">{i.bounce ? "Bounce" : i.style === "swing" ? "Swing" : "Day"}</span>{i.status && i.status !== "fresh" && <span className={`pick-flag ${i.status}`}>{PICK_WORDS[i.status]}</span>}</>}
          sub={[i.tag ? "Passed Trade now rules" : null, ranges?.[i.symbol] ? rangeText(ranges[i.symbol]) : null, `Conviction ${i.conviction}`].filter(Boolean).join(" · ")}
          right={(() => { const c = i.now?.change_pct ?? i.change; return c !== null && c !== undefined ? <span title={i.now?.change_pct ? "Today, live" : "Last session"}>{i.now && <span className="lbl">{dollars(i.now.price)} </span>}<b className={`num ${isNegative(c) ? "down" : "up"}`}>{formatPct(c, { signed: true })}</b></span> : null; })()} />
      ))}</ul>
      {picks.length > 0 && (
        <>
          <h3 className="tr-day" ref={longRef} id="long-term">Long-term to buy and hold</h3>
          <ul className="plain">{picks.slice(0, LONG_SHOWN).map((p) => (
            <Row key={p.symbol} symbol={p.symbol} selected={symbol === p.symbol} onPick={() => pick(p.symbol)} left={<span className="lbl">{longterm?.etfs.includes(p) ? "ETF" : "Stock"}</span>}
              sub={longSub(p)} right={<span title="Quality score out of 100"><b className="num up">{p.score}</b></span>} />
          ))}</ul>
        </>
      )}
    </section>
  );

  const watchMenu = (
    <div className="wl" ref={wlRef}>
      <button type="button" className="icon-btn" aria-haspopup="listbox" aria-expanded={wlOpen} onClick={() => setWlOpen(!wlOpen)}>★ Watchlist{watchList.length ? ` · ${watchList.length}` : ""}</button>
      {wlOpen && (
        <ul className="suggest plain wl-pop" role="listbox" aria-label="Watchlist">
          {watched === null && <li className="lbl wl-note">Loading…</li>}
          {watched !== null && watchList.length === 0 && <li className="lbl wl-note">Nothing on your watchlist. Search a ticker and press Watch.</li>}
          {watchList.map(({ symbol: w, entry: e }) => (
            <li key={w}>
              <button type="button" role="option" aria-selected={symbol === w} onClick={() => { setSymbol(w); setPinned(true); setRealId(null); setWlOpen(false); }}>
                <b>{w}</b>
                <span className="lbl">{e && e.side !== "watch" ? `${e.side === "buy" ? "Buy" : "Short"} · ${e.style === "swing" ? "Swing" : "Day"} · Conviction ${e.conviction}` : e ? `Conviction ${e.conviction}` : "Analysed in tomorrow's morning list"}</span>
                {e ? <b className={`num ${isNegative(e.change_pct) ? "down" : "up"}`}>{formatPct(e.change_pct, { signed: true })}</b> : <span />}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );

  const PANES: { id: Pane; label: string }[] = mode === "real"
    ? [{ id: "trades", label: "Trades" }, { id: "holdings", label: "Holdings" }, { id: "perf", label: "Performance" }, { id: "calendar", label: "Calendar" }, { id: "harvest", label: "Tax-loss" }]
    : [{ id: "trades", label: "Trades" }, { id: "ideas", label: "Suggestions" }];
  const realPane = pane === "perf" ? <PerformanceChart />
    : pane === "calendar" ? <DayCalendar view={accounts} title="Realized gains by day" />
    : pane === "harvest" ? <HarvestPanel inline onClose={() => {}} onOpen={(s) => { setPane("trades"); setSymbol(s); setPinned(true); }} />
    : pane === "holdings" ? holdingsList
    : tradeList;

  // the filters belong to the Trades list; the account picker sits at the top in Real accounts mode
  const filters = pane === "trades" && (
    <div className="card tr-bar in-list">
      <Select label="Status" options={["All", "Open", "Closed"] as const} value={status} onPick={setStatus} />
      {mode !== "real" && <Select label="Type" options={["All", "Day", "Swing"] as const} value={kind} onPick={setKind} />}
      <Select label="Timeline" options={["Today", "5 days", "30 days"] as const} value={span} onPick={setSpan} />
      <Select label="Side" options={["Both", "Long", "Short"] as const} value={side} onPick={setSide} />
    </div>
  );
  const realRows = acctList.filter((a) => chosen.has(a.id));

  return (
    <main className="page" id="main">
      <div className="tr-top">
        <div className="tr-left">
          <div className="seg" role="group" aria-label="Mode">
            {MODES.map((m) => <button key={m.id} type="button" className="seg-btn" aria-pressed={mode === m.id} onClick={() => { setMode(m.id); setPinned(false); setPane("trades"); }}>{m.label}</button>)}
          </div>
          {mode === "manual" && <button type="button" className="btn btn-sm tr-reset" onClick={resetPractice}>Reset account</button>}
          {mode === "real" && <AccountPicker accounts={acctList} chosen={chosen} onToggle={toggleAccount} onReset={() => savePick(null)} onChanged={() => setNonce((n) => n + 1)} />}
        </div>
        <div className="tr-search">{watchMenu}{onMovers && <button type="button" className="icon-btn tr-movers" aria-pressed={moversOpen} onClick={onMovers}>Movers</button>}<TickerSearch onOpen={(s) => { setSymbol(s); setPinned(true); }} /></div>
      </div>
      {mode === "real" && <p className="lbl tr-note">Your Robinhood accounts, read only. Live trading isn't built, so nothing here places a real order.</p>}
      {mode === "auto" && autopilot?.unavailable && <p className="note down" role="alert">{autopilot.unavailable}</p>}

      {mode === "real" ? <RealTiles rows={realRows} holdings={held.length} /> : account ? <PaperTiles a={account} auto={mode === "auto"} /> : <p className="lbl">Loading…</p>}

      <div className="tr-split">
        <div>
          <div className="seg tr-pane" role="group" aria-label="List">
            {PANES.map((p) => <button key={p.id} type="button" className="seg-btn" aria-pressed={pane === p.id} onClick={() => { setPane(p.id); setPinned(false); }}>{p.label}</button>)}
          </div>
          {practiceNote && <p className="lbl tr-pnote" role="status">{practiceNote}</p>}
          {filters}
          {mode === "real" ? realPane : pane === "trades" ? tradeList : suggestions}
        </div>
        <div className="tr-details" ref={detailsRef} style={{ top: stickTop }}>
          {!symbol && <p className="card lbl">Pick a trade or idea to see its chart and details here.</p>}
          {symbol && (
            <div className="tr-topline">
              <PositionStrip symbol={symbol} holdings={live.portfolio?.positions ?? []} practice={paper?.open ?? []} autopilot={autopilot?.account?.open ?? []} accountNames={acctNames} />
              {onPopOut && (
                <button type="button" className="tr-expand" onClick={() => onPopOut(symbol, selection?.levels, selection?.swing)} aria-label={popped.includes(symbol) ? `Show the ${symbol} window` : `Open ${symbol} in its own window`} title={popped.includes(symbol) ? `Show the ${symbol} window` : "Open in its own window you can move, resize or minimize, to compare with others"}>
                  <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M14 4h6v6M20 4l-7.5 7.5M10 20H4v-6M4 20l7.5-7.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
                </button>
              )}
            </div>
          )}
          {symbol && selection && <FactsCard s={selection} />}
          {symbol && <SymbolDetails key={symbol} symbol={symbol} levels={selection?.levels} swing={selection?.swing} actions={actions} onChange={() => setNonce((n) => n + 1)} />}
        </div>
      </div>
    </main>
  );
}
