import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiError, getJson, sendJson, usePoll } from "../api/client";
import type { AccountRow, AccountsView, CalendarDay, LiveState, PaperView } from "../api/types";
import { formatMoney, formatPct } from "../lib/format";
import { DayCalendar } from "./DayCalendar";

const PRACTICE = "practice";
const PERIODS = ["Today", "All"] as const;
const STATES = ["Open", "Closed"] as const;
type Period = (typeof PERIODS)[number];
type State = (typeof STATES)[number];
const END = { open: "Open", target: "Hit target", stop: "Stopped out", timeout: "Timed out", manual: "Closed by you" } as const;
const tone = (v: string | number | null) => (v === null ? "" : Number(v) < 0 ? "down" : Number(v) > 0 ? "up" : "");

const nyDay = (iso: string | Date) => new Date(iso).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
const accountName = (a: { id: string; name?: string | null }) => a.name?.trim() || `Account ${a.id.slice(-4)}`;

interface Row {
  key: string;
  symbol: string;
  kind: "Real" | "Practice";
  detail: string;
  pnl: string | null;
  closeId?: number;
}

interface CalView { month: string; calendar: CalendarDay[]; month_gain: string | null; month_gain_pct: string | null }

const monthOf = (day: string) => `${day.slice(0, 7)}-01`;
function shiftMonth(month: string, by: number): string {
  const d = new Date(`${month}T12:00:00`);
  d.setMonth(d.getMonth() + by);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`;
}

const summaryOf = (names: string[]) => (names.length === 0 ? "None" : names.length <= 2 ? names.join(", ") : `${names.length} selected`);

/** A compact multi-select: a button showing the choice, opening a small list of checkboxes. */
function Dropdown({ label, summary, children, close }: { label: string; summary: string; children: ReactNode; close?: boolean }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="fpick dropdown" ref={ref}>
      <span className="lbl">{label}</span>
      <button type="button" className="drop-btn" aria-haspopup="true" aria-expanded={open} aria-label={label} onClick={() => setOpen(!open)}>{summary}<svg className="chev" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M2.5 4.5l3.5 3.5 3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg></button>
      {open && <div className="drop-pop" role="group" aria-label={`${label} options`} onClick={close ? () => setOpen(false) : undefined}>{children}</div>}
    </div>
  );
}

/** Trades you have booked. Real ones are your Robinhood positions; Practice ones are the dummy
 *  account kept here. Filter by account, period and state; the calendar shows each day's result. */
export function TradesBooked({ live, onOpen }: { live: LiveState; onOpen: (s: string) => void }) {
  const polled = usePoll<PaperView>("/api/paper", 10_000);
  const accounts = usePoll<AccountsView>("/api/accounts", 60_000);
  const [local, setLocal] = useState<PaperView | null>(null);
  const [period, setPeriod] = useState<Period>("Today");
  const [states, setStates] = useState<Set<State>>(new Set<State>(["Open"]));
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const [calOpen, setCalOpen] = useState(false);
  const [month, setMonth] = useState(() => monthOf(nyDay(new Date())));
  const [cal, setCal] = useState<CalView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const paper = local ?? polled;

  const list: AccountRow[] = useMemo(() => accounts?.accounts ?? [], [accounts]);
  const names = new Map(list.map((a) => [a.id, accountName(a)]));
  const defaults = useMemo(() => new Set([PRACTICE, ...list.filter((a) => a.kind === "day").map((a) => a.id)]), [list]);
  const chosen = picked ?? defaults;
  const toggle = (id: string) => {
    const next = new Set(chosen);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setPicked(next);
  };
  const realIds = list.filter((a) => chosen.has(a.id)).map((a) => a.id);
  const withPractice = chosen.has(PRACTICE);
  const today = nyDay(new Date());

  const showOpen = states.has("Open");
  const showClosed = states.has("Closed");
  const toggleState = (s: State) => {
    const next = new Set(states);
    if (next.has(s)) next.delete(s);
    else next.add(s);
    if (next.size > 0) setStates(next); // keep at least one
  };

  const rows: Row[] = [];
  if (showOpen) {
    for (const p of live.portfolio?.positions ?? []) {
      // count only the accounts you picked: a stock held in two accounts shows just that share
      const lots = p.by_account?.filter((l) => chosen.has(l.account));
      if (lots ? lots.length === 0 : !p.accounts.some((a) => chosen.has(a))) continue;
      const qty = lots ? lots.reduce((s, l) => s + Number(l.qty), 0) : Number(p.qty);
      const field = period === "Today" ? "day_pnl" : "total_pnl";
      const pnl = lots
        ? (lots.some((l) => l[field] === null) ? null : lots.reduce((s, l) => s + Number(l[field]), 0).toFixed(2))
        : p[field];
      const where = (lots ? lots.map((l) => l.account) : p.accounts).map((a) => names.get(a) ?? `Account ${a.slice(-4)}`).join(" + ");
      rows.push({ key: `rh-${p.symbol}`, symbol: p.symbol, kind: "Real", pnl, detail: `${qty < 0 ? "Short" : "Long"} · ${Number(qty.toFixed(6))} shares · ${where}` });
    }
  }
  if (withPractice) {
    if (showOpen) {
      for (const t of paper?.open ?? []) {
        rows.push({
          key: `pp-${t.id}`, symbol: t.symbol, kind: "Practice", closeId: t.id, pnl: t.pnl,
          detail: `${t.side === "long" ? "Long" : "Short"} · ${t.qty} shares · in $${Number(t.entry).toFixed(2)} · stop $${Number(t.stop).toFixed(2)} · target $${Number(t.target).toFixed(2)} · practice`,
        });
      }
    }
    if (showClosed) {
      for (const t of paper?.closed ?? []) {
        if (period === "Today" && (!t.closed_at || nyDay(t.closed_at) !== today)) continue;
        rows.push({
          key: `pc-${t.id}`, symbol: t.symbol, kind: "Practice", pnl: t.pnl,
          detail: `${t.side === "long" ? "Long" : "Short"} · ${END[t.state]} · ${Number(t.r_multiple ?? 0).toFixed(2)}R · practice`,
        });
      }
    }
  }

  // today's numbers
  const day = accounts?.day;
  const practiceToday = (paper?.closed ?? []).filter((t) => t.closed_at && nyDay(t.closed_at) === today).reduce((s, t) => s + Number(t.pnl ?? 0), 0);
  const practicePct = paper ? (practiceToday / Number(paper.start_balance)) * 100 : null;

  // the calendar for the accounts chosen, with practice results folded in
  const idsKey = realIds.join(",");
  const closedCount = paper?.closed.length ?? 0;
  useEffect(() => {
    if (!calOpen) return;
    let current = true;
    getJson<{ month: string; calendar: (CalendarDay & { base: string | null })[] }>(
      `/api/accounts/calendar?ids=${encodeURIComponent(idsKey)}&month=${month}`,
    ).then((r) => {
      if (!current) return;
      const byDay = new Map(r.calendar.map((d) => [d.day, { pnl: Number(d.pnl ?? 0), base: Number(d.base ?? 0), has: d.pnl !== null }]));
      if (withPractice) {
        for (const t of paper?.closed ?? []) {
          if (!t.closed_at) continue;
          const d = nyDay(t.closed_at);
          if (monthOf(d) !== month) continue;
          const cur = byDay.get(d) ?? { pnl: 0, base: 0, has: false };
          byDay.set(d, { pnl: cur.pnl + Number(t.pnl ?? 0), base: cur.base, has: true });
        }
      }
      const practiceBase = withPractice && paper ? Number(paper.start_balance) : 0;
      const days = [...byDay].sort(([a], [b]) => a.localeCompare(b)).map(([d, v]) => {
        const base = v.base + practiceBase;
        return { day: d, pnl: v.has ? v.pnl.toFixed(2) : null, pct: v.has && base > 0 ? ((v.pnl / base) * 100).toFixed(2) : null };
      });
      const total = days.reduce((s, d) => s + Number(d.pnl ?? 0), 0);
      const first = days.length > 0 ? byDay.get(days[0].day) : undefined;
      const base0 = first ? first.base + practiceBase : 0;
      setCal({ month: r.month, calendar: days, month_gain: days.length > 0 ? total.toFixed(2) : null, month_gain_pct: base0 > 0 ? ((total / base0) * 100).toFixed(2) : null });
    }, () => current && setCal(null));
    return () => {
      current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calOpen, idsKey, month, withPractice, closedCount]);

  const close = async (id: number) => {
    setError(null);
    try {
      setLocal(await sendJson<PaperView>("POST", `/api/paper/${id}/close`));
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't close that. Try again.");
    }
  };

  return (
    <section className="stack tight" id="trades-booked" aria-label="Trades booked">
      <div className="toolbar">
        <h1>Booked trades</h1>
        <button type="button" className="cal-toggle" aria-haspopup="dialog" aria-label="Calendar of days" title="Calendar of days" onClick={() => setCalOpen(true)}>
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="3.5" y="5" width="17" height="15.5" rx="3" /><path d="M3.5 10h17M8 3v4M16 3v4" /><path d="M8 15l2.5 2.2L16 13" />
          </svg>
        </button>
      </div>
      <div className="today-strip" aria-label="Today">
        <div className="tile">
          <span className="lbl">Day trading today</span>
          <b className={`num ${tone(day?.day_change ?? null)}`}>{day?.day_change == null ? "—" : formatMoney(day.day_change, { signed: true, cents: true })}</b>
          <span className={tone(day?.day_pct ?? null)}>{day?.day_pct == null ? "" : formatPct(day.day_pct, { signed: true })}</span>
        </div>
        <div className="tile">
          <span className="lbl">Realized</span>
          <b className="num">{day?.realized == null ? "—" : formatMoney(day.realized, { signed: true, cents: true })}</b>
          <span className="lbl">{day?.unrealized == null ? "" : `${formatMoney(day.unrealized, { signed: true, cents: true })} still open`}</span>
        </div>
        <div className="tile">
          <span className="lbl">Practice today</span>
          <b className={`num ${tone(practiceToday)}`}>{formatMoney(String(practiceToday), { signed: true, cents: true })}</b>
          <span className="lbl">{practicePct === null ? "" : `${formatPct(String(practicePct), { signed: true })} closed today`}</span>
        </div>
        <div className="tile">
          <span className="lbl">Practice balance</span>
          <b className="num">{paper ? formatMoney(paper.equity, { cents: true }) : "—"}</b>
          <span className="lbl">pretend money</span>
        </div>
      </div>

      <div className="filter-bar" aria-label="Filters">
        <Dropdown label="Accounts" summary={summaryOf([...list.filter((a) => chosen.has(a.id)).map(accountName), ...(withPractice ? ["Practice"] : [])])}>
          {list.map((a) => (
            <label key={a.id} className="opt" data-on={chosen.has(a.id)}><input type="checkbox" checked={chosen.has(a.id)} onChange={() => toggle(a.id)} />{accountName(a)}{a.kind === "day" ? " · Day" : ""}</label>
          ))}
          <label className="opt" data-on={withPractice}><input type="checkbox" checked={withPractice} onChange={() => toggle(PRACTICE)} />Practice</label>
        </Dropdown>
        <Dropdown label="Period" summary={period} close>
          {PERIODS.map((p) => (
            <label key={p} className="opt" data-on={p === period}><input type="radio" name="period" checked={p === period} onChange={() => setPeriod(p)} />{p === "Today" ? "Today" : "All time"}</label>
          ))}
        </Dropdown>
        <Dropdown label="State" summary={summaryOf(STATES.filter((s) => states.has(s)))}>
          {STATES.map((s) => (
            <label key={s} className="opt" data-on={states.has(s)}><input type="checkbox" checked={states.has(s)} onChange={() => toggleState(s)} />{s}</label>
          ))}
        </Dropdown>
      </div>

      {calOpen && (
        <div className="modal-back" role="presentation" onClick={() => setCalOpen(false)}>
          <section className="modal" role="dialog" aria-modal="true" aria-label="Calendar" onClick={(e) => e.stopPropagation()}>
            <div className="row top">
              <div className="row-gap">
                <button type="button" className="icon-btn" aria-label="Previous month" onClick={() => setMonth((m) => shiftMonth(m, -1))}>‹</button>
                <button type="button" className="icon-btn" aria-label="Next month" onClick={() => setMonth((m) => shiftMonth(m, 1))}>›</button>
              </div>
              <button type="button" className="icon-btn" onClick={() => setCalOpen(false)}>Close</button>
            </div>
            <DayCalendar view={cal ?? { month, calendar: [], month_gain: null, month_gain_pct: null }} title="Selected accounts" />
            <p className="lbl note">Days at +2% or more show in strong green. Includes the accounts you picked, and practice if it is on.</p>
          </section>
        </div>
      )}

      {error && <p className="note down" role="alert">{error}</p>}
      {period === "Today" && showOpen && <p className="lbl sub">Real rows show today's change. Switch Period to All for the total since you bought.</p>}
      {showClosed && realIds.length > 0 && <p className="lbl sub">Robinhood closed trades aren't itemised here. Their realized total is in the strip above and the calendar.</p>}
      {rows.length === 0 && <p className="card lbl">Nothing matches these filters.</p>}
      <ul className="plain stack tight">
        {rows.map((r) => (
          <li key={r.key} className="trade-row">
            <button type="button" className="trade-sym" onClick={() => onOpen(r.symbol)}><b>{r.symbol}</b></button>
            <span className={`chip kind-${r.kind.toLowerCase()}`}>{r.kind}</span>
            <span className="lbl grow">{r.detail}</span>
            <b className={`num ${tone(r.pnl)}`}>{r.pnl === null ? "—" : formatMoney(r.pnl, { signed: true, cents: true })}</b>
            {r.closeId !== undefined && <button type="button" className="icon-btn" onClick={() => close(r.closeId as number)}>Close now</button>}
          </li>
        ))}
      </ul>
    </section>
  );
}
