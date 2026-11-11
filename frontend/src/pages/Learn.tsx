import { useEffect, useMemo, useState } from "react";
import { SearchField } from "../components/SearchField";
import { sendJson, usePoll } from "../api/client";
import type { LearningDay, MorningView } from "../api/types";
import { TradeLessons } from "../components/TradeLessons";
import { TrackRecord } from "../components/TrackRecord";
import { LESSONS, WORKED, lessonOfTheDay, type Lesson } from "../lib/lessons";

const TOPICS = ["All", "Indicators", "Setups", "Risk", "Shorting", "Tax"] as const;

/** Today's real reading from the Morning list, if the lesson explains one. */
function liveExample(lesson: Lesson, view: MorningView | null): { symbol: string; text: string } | null {
  if (!lesson.reading || !view) return null;
  const hit = [...view.picks, ...view.watchlist]
    .map((e) => ({ e, r: e.readings.find((r) => r.name === lesson.reading) }))
    .find((x) => x.r);
  return hit && hit.r ? { symbol: hit.e.symbol, text: `${hit.r.name}: ${hit.r.value}. ${hit.r.note}` } : null;
}

function Body({ lesson, example }: { lesson: Lesson; example: { symbol: string; text: string } | null }) {
  return (
    <div className="stack tight">
      <p>{lesson.summary}</p>
      <ul>{lesson.points.map((p) => <li key={p}>{p}</li>)}</ul>
      {WORKED[lesson.id] && <p className="callout"><b>Worked example</b><br />{WORKED[lesson.id]}</p>}
      {example && <p className="callout"><b>Today's real example · {example.symbol}</b><br />{example.text}</p>}
      <p className="note warn"><b>Common mistake:</b> {lesson.mistake}</p>
    </div>
  );
}

export function Learn() {
  const view = usePoll<MorningView>("/api/morning", 60_000);
  const log = usePoll<LearningDay[]>("/api/learn", 300_000);
  const [topic, setTopic] = useState<(typeof TOPICS)[number]>("All");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [saved, setSaved] = useState<LearningDay | null>(null);
  const today = lessonOfTheDay(new Date());
  const example = liveExample(today, view);

  // Save today's lesson and its example once; the server keeps the first one of the day.
  useEffect(() => {
    if (view === null) return;
    sendJson<LearningDay>("POST", "/api/learn/today", {
      lesson_id: today.id, symbol: example?.symbol ?? null, example: example?.text ?? "",
    }).then(setSaved, () => {});
  }, [view === null, example?.symbol]); // eslint-disable-line react-hooks/exhaustive-deps

  const history = useMemo(() => {
    const rows = [...(saved ? [saved] : []), ...(log ?? []).filter((d) => d.day !== saved?.day)];
    return rows.sort((a, b) => b.day.localeCompare(a.day));
  }, [log, saved]);

  const q = query.trim().toLowerCase();
  const shown = LESSONS.filter((l) => (topic === "All" || l.topic === topic)
    && (!q || `${l.title} ${l.summary} ${l.points.join(" ")}`.toLowerCase().includes(q)));
  const titleOf = (id: string) => LESSONS.find((l) => l.id === id)?.title ?? id;

  return (
    <main className="page" id="main">
      <h1>Learn</h1>
      <div className="learn-grid">
        <div className="stack learn-main">
          <section className="card hero" aria-label="Today's lesson">
            <div className="row">
              <span className="chip">Today · {today.topic}</span>
            </div>
            <h2 className="hero-title">{today.title}</h2>
            <Body lesson={today} example={example} />
          </section>

          <TradeLessons />
          <TrackRecord />

          <section className="stack tight" aria-label="Lesson library">
            <h2 className="h">All lessons</h2>
            <SearchField label="Search lessons" placeholder="Search lessons, e.g. RSI, stop, wash sale" value={query} onValue={setQuery} />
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
                  {open === l.id && <Body lesson={l} example={liveExample(l, view)} />}
                </li>
              ))}
              {shown.length === 0 && <li className="lbl">No lessons match.</li>}
            </ul>
          </section>
          <p className="lbl note">General education, not advice. Examples use your Morning list's latest readings.</p>
        </div>

        <aside className="card stack tight learn-log" aria-label="Learning log">
          <h2 className="h">Daily log</h2>
          <p className="lbl">{history.length} {history.length === 1 ? "day" : "days"} saved, each with a real example.</p>
          {history.length === 0 && <p className="lbl">Nothing saved yet. Today's lesson saves when the Morning list loads.</p>}
          <ul className="plain stack tight">
            {history.slice(0, 30).map((d) => (
              <li key={d.day} className="log-row">
                <b>{d.day}</b><br />
                <span>{titleOf(d.lesson_id)}</span>
                {d.example && <span className="lbl"><br />{d.symbol ? `${d.symbol}: ` : ""}{d.example}</span>}
              </li>
            ))}
          </ul>
        </aside>
      </div>
    </main>
  );
}
