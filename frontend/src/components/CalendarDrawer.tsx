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

function Row({ e }: { e: CalendarItem }) {
  return (
    <li className="cal-row" data-mine={e.mine ? "true" : undefined}>
      <span className="cal-when"><b>{dayLabel(e.date)}</b>{e.time && <span className="lbl"> · {e.time}</span>}</span>
      <span className="cal-what">
        {e.symbol && <b className="cal-sym">{e.symbol}</b>} {e.title}
        {e.mine && <span className="cal-mine">yours</span>}
      </span>
      {e.detail && <span className="lbl cal-detail">{e.detail}</span>}
    </li>
  );
}

function Section({ title, items, empty }: { title: string; items: CalendarItem[]; empty: string }) {
  return (
    <section className="cal-section" aria-label={title}>
      <h3>{title}</h3>
      {items.length === 0 ? <p className="lbl">{empty}</p> : <ul className="plain">{items.map((e) => <Row key={`${e.kind}${e.date}${e.symbol ?? e.title}`} e={e} />)}</ul>}
    </section>
  );
}

/** What is coming up: the next few market-wide events, earnings and IPOs. Information only. */
export function CalendarDrawer({ onClose }: { onClose: () => void }) {
  const [days, setDays] = useState(7);
  const view = usePoll<CalendarView>(`/api/calendar?days=${days}`, 30 * 60_000);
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
      {view === null && <p className="lbl">Loading…</p>}
      {view && (
        <>
          <Section title="Market-wide" items={view.macro} empty="Nothing big scheduled." />
          <Section title="Earnings" items={view.earnings} empty="No big reports in this window." />
          <Section title="IPOs" items={view.ipos} empty="No IPOs expected in this window." />
          <p className="lbl sub">Your stocks come first among earnings. Dates can move; check the company before acting.</p>
        </>
      )}
    </aside>
  );
}
