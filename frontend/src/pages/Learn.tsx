import { useMemo, useRef, useState, type ReactNode } from "react";
import { SearchField } from "../components/SearchField";
import { LessonDiagram } from "../components/LearnDiagrams";
import { usePoll } from "../api/client";
import type { MorningView } from "../api/types";
import { CONCEPT } from "../lib/concepts";
import { LESSONS, WORKED, lessonOfTheDay, type Lesson } from "../lib/lessons";

const TAGS = ["All", "Indicators", "Setups", "Risk", "Shorting", "Tax"] as const;
type Tag = (typeof TAGS)[number];

interface Item {
  id: string;
  tag: Exclude<Tag, "All">;
  title: string;
  sub: string;
  search: string;
  badge?: string;
  tone?: "up" | "down";
  detail: ReactNode;
}

/** Today's real reading from the Morning list, if the lesson explains one. */
function liveExample(lesson: Lesson, view: MorningView | null): { symbol: string; text: string } | null {
  if (!lesson.reading || !view) return null;
  const hit = [...view.picks, ...view.watchlist]
    .map((e) => ({ e, r: e.readings.find((r) => r.name === lesson.reading) }))
    .find((x) => x.r);
  return hit && hit.r ? { symbol: hit.e.symbol, text: `${hit.r.name}: ${hit.r.value}. ${hit.r.note}` } : null;
}

function LessonDetail({ lesson, example, today }: { lesson: Lesson; example: { symbol: string; text: string } | null; today: boolean }) {
  const concept = CONCEPT[lesson.id] ?? [];
  return (
    <article className="stack learn-article" aria-label={lesson.title}>
      <div className="row-gap">
        <span className="chip">{lesson.topic}</span>
        {today && <span className="chip today-chip">Today's lesson</span>}
      </div>
      <h2 className="hero-title">{lesson.title}</h2>
      <p className="lead">{lesson.summary}</p>
      {concept.length > 0 && (
        <section className="stack tight" aria-label="The concept">
          <h3 className="h">The concept</h3>
          {concept.map((p) => <p key={p}>{p}</p>)}
        </section>
      )}
      <LessonDiagram id={lesson.id} />
      <section className="stack tight" aria-label="Key points">
        <h3 className="h">Key points</h3>
        <ul className="points">{lesson.points.map((p) => <li key={p}>{p}</li>)}</ul>
      </section>
      {WORKED[lesson.id] && <p className="callout"><b>Example with numbers</b><br />{WORKED[lesson.id]}</p>}
      {example && <p className="callout live"><b>Today's real example · {example.symbol}</b><br />{example.text}</p>}
      <p className="note warn"><b>Common mistake:</b> {lesson.mistake}</p>
      <p className="lbl note">General education, not advice.{lesson.topic === "Tax" ? " Tax details are for the United States and change; check with a tax professional." : ""}</p>
    </article>
  );
}

export function Learn() {
  const view = usePoll<MorningView>("/api/morning", 60_000);
  const [tag, setTag] = useState<Tag>("All");
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const detailRef = useRef<HTMLDivElement>(null);
  const today = lessonOfTheDay(new Date());

  const items: Item[] = useMemo(() => {
    const lessons: Item[] = LESSONS.map((l) => ({
      id: l.id, tag: l.topic, title: l.title, sub: l.summary, badge: l.id === today.id ? "Today" : undefined,
      search: `${l.title} ${l.summary} ${l.points.join(" ")} ${(CONCEPT[l.id] ?? []).join(" ")}`,
      detail: <LessonDetail lesson={l} today={l.id === today.id} example={liveExample(l, view)} />,
    }));
    return lessons;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, today.id]);

  const q = query.trim().toLowerCase();
  const shown = items.filter((i) => (tag === "All" || i.tag === tag) && (!q || `${i.title} ${i.search}`.toLowerCase().includes(q)));
  const current = shown.find((i) => i.id === picked) ?? shown.find((i) => i.badge === "Today") ?? shown[0] ?? null;
  const count = (t: Tag) => (t === "All" ? items.length : items.filter((i) => i.tag === t).length);

  const choose = (id: string) => {
    setPicked(id);
    if (typeof window !== "undefined" && window.innerWidth < 900) detailRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  };

  return (
    <main className="page" id="main">
      <h1>Learn</h1>
      <div className="learn-split">
        <aside className="learn-list-panel" aria-label="Learning library">
          <SearchField label="Search learning" placeholder="Search RSI, stop, wash sale…" value={query} onValue={setQuery} />
          <div className="learn-tags" role="group" aria-label="Topic">
            {TAGS.map((t) => (
              <button key={t} type="button" className="chip-button" aria-pressed={tag === t} onClick={() => setTag(t)}>
                {t} <span className="count">{count(t)}</span>
              </button>
            ))}
          </div>
          <ul className="plain learn-list" aria-label="All entries">
            {shown.map((i) => (
              <li key={i.id}>
                <button type="button" className="learn-row" aria-current={current?.id === i.id} data-tone={i.tone} onClick={() => choose(i.id)}>
                  <span className="learn-row-top">
                    <b>{i.title}</b>
                    <span className="learn-row-pills">{i.badge && <span className="chip today-chip">{i.badge}</span>}<span className="chip learn-pill">{i.tag}</span></span>
                  </span>
                  <span className="learn-row-sub">{i.sub}</span>
                </button>
              </li>
            ))}
            {shown.length === 0 && <li className="lbl">Nothing matches.</li>}
          </ul>
        </aside>
        <div className="learn-detail" ref={detailRef}>
          {current ? current.detail : <p className="card lbl">Pick an entry on the left.</p>}
        </div>
      </div>
    </main>
  );
}
