import { useMemo, useState } from "react";
import { sendJson, usePoll } from "../api/client";
import type { AutopilotView, LiveState, LongTermView, MorningView, PaperRow, PaperView } from "../api/types";
import { buildIdeas } from "../components/Contenders";
import { MarketPulse } from "../components/MarketPulse";
import { SymbolPanel, TickerSearch } from "../components/TickerSearch";
import { formatMoney, formatPct, isNegative } from "../lib/format";
import { dayHeading, daysAgo, etDay, etTime } from "../lib/when";

type Mode = "auto" | "manual" | "real";
type Kind = "All" | "Day" | "Swing" | "Long-term";
type Span = "Today" | "5 days" | "30 days";
type Side = "Both" | "Long" | "Short";

const MODES: { id: Mode; label: string }[] = [
  { id: "auto", label: "Auto practice" },
  { id: "manual", label: "Manual practice" },
  { id: "real", label: "Real accounts" },
];
const END: Record<string, string> = { open: "Open", target: "Hit target", stop: "Stopped out", timeout: "Timed out", manual: "Closed early" };
const SPAN_DAYS: Record<Span, number> = { Today: 0, "5 days": 5, "30 days": 30 };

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

function Tile({ label, children, sub }: { label: string; children: React.ReactNode; sub?: string }) {
  return <div className="tr-tile"><span className="lbl tr-cap">{label}</span><b className="num tr-big">{children}</b>{sub && <span className="lbl">{sub}</span>}</div>;
}

const sideTag = (r: PaperRow) => <span className={`side ${r.side === "long" ? "buy" : "short"}`}>{r.side === "long" ? "Long" : "Short"}</span>;

function PaperTiles({ a, auto }: { a: PaperView; auto: boolean }) {
  const ret = Number(a.start_balance) ? ((Number(a.equity) - Number(a.start_balance)) / Number(a.start_balance)) * 100 : 0;
  const open = a.open.length;
  return (
    <div className="tr-tiles">
      <Tile label="Account value" sub={`${formatPct(ret.toFixed(2), { signed: true })} since start`}>{formatMoney(a.equity, { cents: true })}</Tile>
      <Tile label="Realized" sub={auto ? "Autopilot, closed trades" : "Closed practice trades"}><Money v={a.realized} /></Tile>
      <Tile label="Open P&L" sub={`${open} open`}><Money v={a.unrealized} /></Tile>
      <Tile label="Win rate" sub={`${a.stats.trades} closed`}>{a.stats.win_rate !== null ? `${Math.round(Number(a.stats.win_rate) * 100)}%` : "—"}</Tile>
      <Tile label="Expectancy" sub="Average R per trade">{a.stats.expectancy_r !== null ? `${Number(a.stats.expectancy_r) >= 0 ? "+" : "−"}${Math.abs(Number(a.stats.expectancy_r)).toFixed(2)}R` : "—"}</Tile>
    </div>
  );
}

function RealTiles({ live }: { live: LiveState }) {
  const p = live.portfolio;
  return (
    <div className="tr-tiles">
      <Tile label="Account value">{p?.equity ? formatMoney(p.equity, { cents: true }) : "—"}</Tile>
      <Tile label="Today"><Money v={p?.day_pnl ?? null} /></Tile>
      <Tile label="Realized today"><Money v={p?.realized_today ?? null} /></Tile>
      <Tile label="Buying power">{p?.buying_power ? formatMoney(p.buying_power, { cents: true }) : "—"}</Tile>
      <Tile label="Holdings" sub="Read only">{p?.positions.length ?? "—"}</Tile>
    </div>
  );
}

function Row({ selected, onPick, symbol, left, right, sub }: { selected: boolean; onPick: () => void; symbol: string; left?: React.ReactNode; right?: React.ReactNode; sub?: React.ReactNode }) {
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

export function Trade({ live }: { live: LiveState }) {
  const [mode, setMode] = useState<Mode>("auto");
  const [pane, setPane] = useState<"trades" | "ideas">("trades");
  const [kind, setKind] = useState<Kind>("All");
  const [span, setSpan] = useState<Span>("5 days");
  const [side, setSide] = useState<Side>("Both");
  const [top, setTop] = useState(true);
  const [symbol, setSymbol] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  const autopilot = usePoll<AutopilotView>("/api/autopilot", 15_000);
  const paper = usePoll<PaperView>(`/api/paper?n=${nonce}`, 15_000);
  const morning = usePoll<MorningView>(`/api/morning?n=${nonce}`, 5_000);
  const longterm = usePoll<LongTermView>("/api/longterm", 3_600_000);

  const account = mode === "auto" ? autopilot?.account ?? null : mode === "manual" ? paper : null;
  const reasons = useMemo(() => {
    const m = new Map<number, string>();
    for (const d of autopilot?.days ?? []) for (const r of d.results) if (r.trade_id !== undefined) m.set(r.trade_id, r.note);
    return m;
  }, [autopilot]);

  const fits = (r: PaperRow) => (kind === "All" || (kind === "Day" && r.style === "day") || (kind === "Swing" && r.style === "swing"))
    && (side === "Both" || (side === "Long") === (r.side === "long"));
  const open = (account?.open ?? []).filter(fits);
  const closed = groupClosed((account?.closed ?? []).filter(fits), span);
  const ideas = useMemo(() => buildIdeas(morning, live.signals).filter((i) => i.side !== "watch"), [morning, live.signals]);
  const shown = ideas
    .filter((i) => (kind === "All" || (kind === "Day" && i.style === "day") || (kind === "Swing" && i.style === "swing")) && (side === "Both" || (side === "Long") === (i.side === "buy")))
    .slice(0, top ? 5 : 40);
  const picks = [...(longterm?.stocks ?? []), ...(longterm?.etfs ?? [])];
  const sel = [...(account?.open ?? []), ...(account?.closed ?? [])].find((r) => r.symbol === symbol) ?? null;

  const closeNow = async (id: number) => {
    await sendJson("POST", `/api/paper/${id}/close`);
    setNonce((n) => n + 1);
  };

  const trades = (
    <>
      {mode === "real" ? (
        <section className="card tr-list" aria-label="Holdings">
          <h3 className="tr-day">Holdings now</h3>
          {(live.portfolio?.positions ?? []).length === 0 && <p className="lbl">No holdings.</p>}
          <ul className="plain">
            {(live.portfolio?.positions ?? []).map((p) => (
              <Row key={p.symbol} symbol={p.symbol} selected={symbol === p.symbol} onPick={() => setSymbol(p.symbol)}
                sub={`${Number(p.qty)} shares`} right={<Money v={p.total_pnl} />} />
            ))}
          </ul>
        </section>
      ) : (
        <section className="card tr-list" aria-label="Trades">
          {!account && <p className="lbl">Loading…</p>}
          {account && open.length === 0 && closed.length === 0 && <p className="lbl">{mode === "auto" ? "No Autopilot trades match this filter." : "No practice trades match this filter. Pick an idea and press Practice."}</p>}
          {open.length > 0 && <><h3 className="tr-day">Open now</h3><ul className="plain">{open.map((r) => (
            <Row key={r.id} symbol={r.symbol} selected={symbol === r.symbol} onPick={() => setSymbol(r.symbol)} left={<>{sideTag(r)} <span className="lbl">{r.style === "swing" ? "Swing" : "Day"}</span></>}
              sub={`Opened ${etDay(r.opened_at).slice(5)} ${etTime(r.opened_at)}`} right={<Money v={r.pnl} />} />
          ))}</ul></>}
          {closed.map(([day, rows]) => (
            <div key={day}><h3 className="tr-day">{dayHeading(day)}</h3><ul className="plain">{rows.map((r) => (
              <Row key={r.id} symbol={r.symbol} selected={symbol === r.symbol} onPick={() => setSymbol(r.symbol)} left={<>{sideTag(r)} <span className="lbl">{r.style === "swing" ? "Swing" : "Day"}</span></>}
                sub={`${etTime(r.opened_at)} to ${etTime(r.closed_at)} · ${END[r.state]}`} right={<Money v={r.pnl} />} />
            ))}</ul></div>
          ))}
        </section>
      )}
    </>
  );

  const suggestions = (
    <section className="card tr-list" aria-label="Suggestions">
      <div className="tr-chips">
        {(["Both", "Long", "Short"] as Side[]).map((s) => <button key={s} type="button" className="chip-button" aria-pressed={side === s} onClick={() => setSide(s)}>{s === "Both" ? "All" : s === "Long" ? "Buy" : "Sell"}</button>)}
        <button type="button" className="chip-button" aria-pressed={top} onClick={() => setTop(!top)}>Top 5</button>
      </div>
      {morning === null && <p className="lbl">Loading…</p>}
      {morning && kind !== "Long-term" && shown.length === 0 && <p className="lbl">{morning.building ? "Building today's list. The first time takes a minute or two." : "Nothing matches this filter."}</p>}
      {kind !== "Long-term" && <ul className="plain">{shown.map((i) => (
        <Row key={i.symbol} symbol={i.symbol} selected={symbol === i.symbol} onPick={() => setSymbol(i.symbol)}
          left={<><span className={`side ${i.side}`}>{i.side === "buy" ? "Buy" : "Short"}</span> <span className="lbl">{i.bounce ? "Bounce" : i.style === "swing" ? "Swing" : "Day"}</span></>}
          sub={i.tag ? "Passed Trade now rules" : undefined}
          right={i.change !== null ? <b className={`num ${isNegative(i.change) ? "down" : "up"}`}>{formatPct(i.change, { signed: true })}</b> : null} />
      ))}</ul>}
      {(kind === "All" || kind === "Long-term") && picks.length > 0 && (
        <>
          <h3 className="tr-day">Long-term to buy and hold</h3>
          <ul className="plain">{picks.slice(0, kind === "Long-term" ? 10 : 4).map((p) => (
            <Row key={p.symbol} symbol={p.symbol} selected={symbol === p.symbol} onPick={() => setSymbol(p.symbol)} left={<span className="lbl">{longterm?.etfs.includes(p) ? "ETF" : "Stock"}</span>}
              sub={p.plan.status_text} right={<b className="num up">{p.score}</b>} />
          ))}</ul>
        </>
      )}
    </section>
  );

  const facts = sel && (
    <section className="card tr-facts" aria-label="Trade facts">
      <div><span className="lbl tr-cap">Direction</span><b>{sideTag(sel)} {sel.style === "swing" ? "Swing" : "Day"}</b></div>
      <div><span className="lbl tr-cap">Shares</span><b className="num">{sel.qty}</b></div>
      <div><span className="lbl tr-cap">Entry</span><b className="num">${Number(sel.entry).toFixed(2)}</b></div>
      <div><span className="lbl tr-cap">Stop</span><b className="num">${Number(sel.stop).toFixed(2)}</b></div>
      <div><span className="lbl tr-cap">Target</span><b className="num">${Number(sel.target).toFixed(2)}</b></div>
      <div><span className="lbl tr-cap">{sel.exit_price ? "Exit" : "Now"}</span><b className="num">{sel.exit_price ?? sel.price ? `$${Number(sel.exit_price ?? sel.price).toFixed(2)}` : "—"}</b></div>
      <div><span className="lbl tr-cap">Opened</span><b>{etDay(sel.opened_at).slice(5)} {etTime(sel.opened_at)}</b></div>
      <div><span className="lbl tr-cap">Closed</span><b>{sel.closed_at ? `${etDay(sel.closed_at).slice(5)} ${etTime(sel.closed_at)}` : "Open"}</b></div>
      <div><span className="lbl tr-cap">Result</span><b><Money v={sel.pnl} /> {sel.r_multiple !== null && <span className="lbl">{Number(sel.r_multiple) >= 0 ? "+" : "−"}{Math.abs(Number(sel.r_multiple)).toFixed(2)}R</span>}</b></div>
      {mode === "auto" && reasons.get(sel.id) && <p className="tr-reason"><span className="lbl tr-cap">Sonnet's reason</span>{reasons.get(sel.id)}</p>}
      {mode === "manual" && sel.state === "open" && <button type="button" className="btn btn-sm" onClick={() => closeNow(sel.id)}>Close this trade</button>}
    </section>
  );

  return (
    <main className="page" id="main">
      <div className="tr-top">
        <div className="seg" role="group" aria-label="Mode">
          {MODES.map((m) => <button key={m.id} type="button" className="seg-btn" aria-pressed={mode === m.id} onClick={() => { setMode(m.id); if (m.id === "auto" || m.id === "real") setPane("trades"); }}>{m.label}</button>)}
        </div>
        <div className="tr-search"><MarketPulse /><TickerSearch onOpen={setSymbol} /></div>
      </div>
      {mode === "real" && <p className="lbl tr-note">Your Robinhood account, read only. Nothing here places a real order.</p>}
      {mode !== "real" && autopilot?.unavailable && mode === "auto" && <p className="note down" role="alert">{autopilot.unavailable}</p>}

      <div className="card tr-bar">
        <Chips label="Type" options={["All", "Day", "Swing", "Long-term"] as const} value={kind} onPick={(k) => { setKind(k); if (k === "Long-term") setPane("ideas"); }} />
        <Chips label="Timeline" options={["Today", "5 days", "30 days"] as const} value={span} onPick={setSpan} />
        <Chips label="Side" options={["Both", "Long", "Short"] as const} value={side} onPick={setSide} />
      </div>

      {mode === "real" ? <RealTiles live={live} /> : account ? <PaperTiles a={account} auto={mode === "auto"} /> : <p className="lbl">Loading…</p>}

      <div className="tr-split">
        <div>
          {mode !== "real" && (
            <div className="seg tr-pane" role="group" aria-label="List">
              <button type="button" className="seg-btn" aria-pressed={pane === "trades"} onClick={() => setPane("trades")}>Trades</button>
              <button type="button" className="seg-btn" aria-pressed={pane === "ideas"} onClick={() => setPane("ideas")}>Suggestions</button>
            </div>
          )}
          {mode === "real" ? trades : pane === "trades" ? trades : suggestions}
        </div>
        <div className="tr-details">
          {!symbol && <p className="card lbl">Pick a trade or idea to see its chart and details here.</p>}
          {symbol && facts}
          {symbol && <SymbolPanel key={symbol} inline symbol={symbol} onClose={() => setSymbol(null)} onChange={() => setNonce((n) => n + 1)} />}
        </div>
      </div>
    </main>
  );
}
