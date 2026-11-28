import { useState } from "react";
import { usePoll } from "../api/client";
import type { CalendarItem, CalendarView } from "../api/types";

/** "Today", "Tomorrow", or "Thu, Nov 19" for a YYYY-MM-DD day. */
export function dayLabel(iso: string, now = new Date()): string {
  const d = new Date(`${iso}T12:00:00`);
  const t = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 12);
  const diff = Math.round((d.getTime() - t.getTime()) / 86_400_000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Tomorrow";
  return d.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
}

/** True when one of your own stocks reports within two days. */
export function soonForMe(view: CalendarView | null, now = new Date()): boolean {
  return !!view?.earnings.some((e) => e.mine && ["Today", "Tomorrow"].includes(dayLabel(e.date, now)));
}

const KIND_LABEL = { macro: "Market", earnings: "Earnings", ipo: "IPO" } as const;
const FILTERS = [["all", "All"], ["macro", "Market-wide"], ["earnings", "Earnings"], ["ipo", "IPOs"]] as const;
type Filter = (typeof FILTERS)[number][0];
const EMPTY: Record<Filter, string> = {
  all: "Nothing scheduled in this window.", macro: "Nothing big scheduled.", earnings: "No big reports in this window.", ipo: "No IPOs expected in this window.",
};

function Row({ e, tag }: { e: CalendarItem; tag: boolean }) {
  return (
    <li className="cal-row" data-mine={e.mine ? "true" : undefined}>
      <span className="cal-when"><b>{dayLabel(e.date)}</b>{e.time && <span className="lbl"> · {e.time}</span>}</span>
      <span className="cal-what">
        {tag && <span className={`cal-kind ${e.kind}`}>{KIND_LABEL[e.kind]}</span>}
        {e.symbol && <b className="cal-sym">{e.symbol}</b>} {e.title}
        {e.mine && <span className="cal-mine">yours</span>}
      </span>
      {e.detail && <span className="lbl cal-detail">{e.detail}</span>}
    </li>
  );
}

/** What is coming up: market-wide events, earnings and IPOs as filters over one list. Information only. */
export function CalendarDrawer({ onClose }: { onClose: () => void }) {
  const [days, setDays] = useState(7);
  const [filter, setFilter] = useState<Filter>("all");
  const view = usePoll<CalendarView>(`/api/calendar?days=${days}`, 30 * 60_000);
  const all = view ? [...view.macro, ...view.earnings, ...view.ipos].sort((a, b) => (a.date === b.date ? 0 : a.date < b.date ? -1 : 1)) : [];
  const shown = filter === "all" ? all : all.filter((e) => e.kind === filter);
  const count = (f: Filter) => (f === "all" ? all.length : all.filter((e) => e.kind === f).length);
  return (
    <aside className="drawer" aria-label="Coming up">
      <div className="drawer-head">
        <h2>Coming up</h2>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Collapse coming up">⟩</button>
      </div>
      <div className="news-filters" role="group" aria-label="How far ahead">
        <button type="button" className="chip-button" aria-pressed={days === 7} onClick={() => setDays(7)}>Next 7 days</button>
        <button type="button" className="chip-button" aria-pressed={days === 30} onClick={() => setDays(30)}>Next 30 days</button>
      </div>
      <div className="news-filters cal-filters" role="group" aria-label="What kind">
        {FILTERS.map(([id, label]) => (
          <button key={id} type="button" className="chip-button" aria-pressed={filter === id} onClick={() => setFilter(id)}>{label}{view && <span className="count"> {count(id)}</span>}</button>
        ))}
      </div>
      {view === null && <p className="lbl">Loading…</p>}
      {view && (
        <section className="cal-section" aria-label="Upcoming events">
          {shown.length === 0 ? <p className="lbl">{EMPTY[filter]}</p> : <ul className="plain">{shown.map((e) => <Row key={`${e.kind}${e.date}${e.symbol ?? e.title}`} e={e} tag={filter === "all"} />)}</ul>}
          <p className="lbl sub">Your stocks come first among earnings. Dates can move; check the company before acting.</p>
        </section>
      )}
    </aside>
  );
}
