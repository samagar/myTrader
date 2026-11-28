import type { AccountsView } from "../api/types";

type CalendarView = Pick<AccountsView, "month" | "calendar" | "month_gain" | "month_gain_pct">;
import { DASH, formatMoney, formatPct, isNegative, signOf } from "../lib/format";

const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri"];

function cells(month: string) {
  const [y, m] = month.split("-").map(Number);
  const out: ({ day: string; n: number } | null)[] = [];
  const last = new Date(y, m, 0).getDate();
  for (let n = 1; n <= last; n++) {
    const dow = new Date(y, m - 1, n).getDay();
    if (dow === 0 || dow === 6) continue;
    if (out.length === 0) for (let i = 1; i < dow; i++) out.push(null);
    out.push({ day: `${month.slice(0, 8)}${String(n).padStart(2, "0")}`, n });
  }
  return out;
}

/** Realized gains by day for the Day trading accounts, with the month's total. */
export function DayCalendar({ view, title = "Day trading" }: { view: CalendarView | null; title?: string }) {
  const byDay = new Map((view?.calendar ?? []).map((d) => [d.day, d]));
  const month = view?.month ?? new Date().toISOString().slice(0, 8) + "01";
  const label = new Date(`${month}T12:00:00`).toLocaleDateString("en-US", { month: "long", year: "numeric" });
  const g = view?.month_gain ?? null;
  const tone = signOf(g) === 1 ? "up" : signOf(g) === -1 ? "down" : "";
  return (
    <section className="card" aria-label="Day trading calendar">
      <div className="row top">
        <div>
          <h2 className="h">{title} · {label}</h2>
          <span className="lbl">Realized gains and losses by day</span>
        </div>
        <div className="month-sum">
          <b className={`num ${tone}`} data-testid="month-gain">{g == null ? DASH : formatMoney(g, { signed: true, cents: true })}</b>
          <span className={tone}>{view?.month_gain_pct == null ? "" : formatPct(view.month_gain_pct, { signed: true })} <span className="lbl">this month</span></span>
        </div>
      </div>
      <ol className="cal" aria-label="Daily realized gains">
        {WEEK.map((w) => <li key={w} className="cal-head" aria-hidden="true">{w}</li>)}
        {cells(month).map((c, i) => {
          if (!c) return <li key={`b${i}`} className="cal-cell blank" aria-hidden="true" />;
          const d = byDay.get(c.day);
          const kind = !d || d.pnl == null ? "none" : signOf(d.pnl) === 0 ? "flat" : isNegative(d.pnl) ? "down" : d.pct != null && Number(d.pct) >= 2 ? "great" : "up";
          return (
            <li key={c.day} className="cal-cell" data-kind={kind} aria-label={`${c.day}, ${d?.pnl == null ? "no data" : formatMoney(d.pnl, { signed: true, cents: true })}`}>
              <span className="cal-n">{c.n}</span>
              {d?.pnl != null && <b className="num">{formatMoney(d.pnl, { signed: true })}</b>}
              {d?.pct != null && <span className="cal-pct">{formatPct(d.pct, { signed: true })}</span>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
