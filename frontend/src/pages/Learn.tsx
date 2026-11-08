import { useState } from "react";
import { usePoll } from "../api/client";
import type { MorningView } from "../api/types";
import { LESSONS, lessonOfTheDay, type Lesson } from "../lib/lessons";

const TOPICS = ["All", "Indicators", "Setups", "Risk", "Shorting", "Tax"] as const;

function Example({ lesson, view }: { lesson: Lesson; view: MorningView | null }) {
  if (!lesson.reading || !view) return null;
  const hit = [...view.picks, ...view.watchlist]
    .map((e) => ({ e, r: e.readings.find((r) => r.name === lesson.reading) }))
    .find((x) => x.r);
  if (!hit || !hit.r) return null;
  return (
    <p className="callout">
      <b>Today's example · {hit.e.symbol}</b>
      <br />
      {hit.r.name}: <b>{hit.r.value}</b>. {hit.r.note}
    </p>
  );
}

function Body({ lesson, view }: { lesson: Lesson; view: MorningView | null }) {
  return (
    <div className="stack tight">
      <p>{lesson.summary}</p>
      <ul>{lesson.points.map((p) => <li key={p}>{p}</li>)}</ul>
      <p className="note warn"><b>Common mistake:</b> {lesson.mistake}</p>
      <Example lesson={lesson} view={view} />
    </div>
  );
}

export function Learn() {
  const view = usePoll<MorningView>("/api/morning", 60_000);
  const [topic, setTopic] = useState<(typeof TOPICS)[number]>("All");
  const [open, setOpen] = useState<string | null>(null);
  const today = lessonOfTheDay(new Date());
  const shown = LESSONS.filter((l) => topic === "All" || l.topic === topic);
  return (
    <main className="page" id="main">
      <h1>Learn</h1>
      <div className="stack">
        <section className="card" aria-label="Today's lesson">
          <span className="lbl">Today's lesson · {today.topic}</span>
          <h2 className="h">{today.title}</h2>
          <Body lesson={today} view={view} />
        </section>
        <div className="pills" role="group" aria-label="Topic">
          {TOPICS.map((t) => <button key={t} type="button" className="pill-btn" aria-pressed={topic === t} onClick={() => setTopic(t)}>{t}</button>)}
        </div>
        <ul className="plain stack tight" aria-label="All lessons">
          {shown.map((l) => (
            <li key={l.id} className="card lesson">
              <button type="button" className="fold" aria-expanded={open === l.id} onClick={() => setOpen(open === l.id ? null : l.id)}>
                <span aria-hidden="true">{open === l.id ? "▾" : "▸"}</span>
                <b>{l.title}</b> <span className="lbl">{l.topic}</span>
              </button>
              {open === l.id && <Body lesson={l} view={view} />}
            </li>
          ))}
        </ul>
        <p className="lbl note">General education, not advice. Examples use your Morning list's latest readings.</p>
      </div>
    </main>
  );
}
