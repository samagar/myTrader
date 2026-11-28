import type { PaperRow } from "../api/types";
import { etDay } from "./when";

export interface DayLine { day: string; placed: number; profit: number; loss: number; realized: number; open: number; unrealized: number }

/** One line per day for a practice account: trades placed that day, what closed that day (profit from the
 *  winners, loss from the losers, net realized) and what is still open from that day's trades (not realized). */
export function dailySummary(open: PaperRow[], closed: PaperRow[]): DayLine[] {
  const by = new Map<string, DayLine>();
  const line = (day: string): DayLine => {
    let l = by.get(day);
    if (!l) { l = { day, placed: 0, profit: 0, loss: 0, realized: 0, open: 0, unrealized: 0 }; by.set(day, l); }
    return l;
  };
  for (const r of [...open, ...closed]) line(etDay(r.opened_at)).placed += 1;
  for (const r of open) { const l = line(etDay(r.opened_at)); l.open += 1; l.unrealized += Number(r.pnl ?? 0); }
  for (const r of closed) {
    if (!r.closed_at) continue;
    const p = Number(r.pnl ?? 0), l = line(etDay(r.closed_at));
    if (p > 0) l.profit += p; else l.loss += p;
    l.realized += p;
  }
  return [...by.values()].sort((a, b) => (a.day < b.day ? 1 : -1));
}

export type Span = "today" | "week" | "month" | "all";
export const SPAN_LABEL: Record<Span, string> = { today: "Today", week: "7 days", month: "30 days", all: "All time" };
const SPAN_BACK: Record<Span, number> = { today: 0, week: 6, month: 29, all: Infinity };

/** The first New York day inside the span, or null for all time. */
export function spanFirstDay(span: Span, now = new Date()): string | null {
  return span === "all" ? null : etDay(new Date(now.getTime() - SPAN_BACK[span] * 86_400_000).toISOString());
}

/** Closed trades that closed inside the span (days counted in New York time). */
export function closedIn(rows: PaperRow[], span: Span, now = new Date()): PaperRow[] {
  const first = spanFirstDay(span, now);
  return first === null ? rows : rows.filter((r) => r.closed_at && etDay(r.closed_at) >= first);
}
