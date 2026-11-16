import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { SearchField } from "../components/SearchField";
import { LessonDiagram } from "../components/LearnDiagrams";
import { TradeLessons } from "../components/TradeLessons";
import { TrackRecord } from "../components/TrackRecord";
import { ApiError, getJson, request, sendJson, usePoll } from "../api/client";
import type { LearningDay, LearningNote, MorningView, PaperRow, PaperView } from "../api/types";
import { formatMoney } from "../lib/format";
import { CONCEPT } from "../lib/concepts";
import { LESSONS, WORKED, lessonOfTheDay, type Lesson } from "../lib/lessons";
import { END_LABEL, reviewTrade, rLabel } from "../lib/review";

const TAGS = ["All", "Indicators", "Setups", "Risk", "Shorting", "Tax", "Learning"] as const;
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

function TradeDetail({ t }: { t: PaperRow }) {
  const rv = reviewTrade(t);
  const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "—");
  const money = (v: string | null) => (v === null ? "—" : formatMoney(v, { cents: true }));
  return (
    <article className="stack learn-article" aria-label={`${t.symbol} trade review`}>
      <div className="row-gap"><span className="chip kind-practice">Practice trade</span><span className="chip">{END_LABEL[t.state]}</span></div>
      <h2 className="hero-title">{t.symbol} · {t.style === "swing" ? "Swing" : "Day"} {t.side === "long" ? "long" : "short"}</h2>
      <p className="lead">{rv.headline} Result <b className={Number(t.r_multiple ?? 0) < 0 ? "down" : "up"}>{rLabel(t.r_multiple)}</b>{t.pnl !== null && <> ({formatMoney(t.pnl, { signed: true, cents: true })})</>}.</p>
      <dl className="facts">
        <div><dt>Opened</dt><dd>{when(t.opened_at)}</dd></div>
        <div><dt>Closed</dt><dd>{when(t.closed_at)}</dd></div>
        <div><dt>Shares</dt><dd>{t.qty}</dd></div>
        <div><dt>Entry</dt><dd>{money(t.entry)}</dd></div>
        <div><dt>Stop</dt><dd>{money(t.stop)}</dd></div>
        <div><dt>Target</dt><dd>{money(t.target)}</dd></div>
        <div><dt>Exit</dt><dd>{money(t.exit_price)}</dd></div>
        <div><dt>Risked</dt><dd>{money(t.risk_usd)}</dd></div>
      </dl>
      <section className="stack tight"><h3 className="h">What it teaches</h3><p>{rv.learned}</p></section>
      {rv.next.length > 0 && (
        <section className="stack tight"><h3 className="h">Ask yourself next time</h3><ul className="points">{rv.next.map((n) => <li key={n}>{n}</li>)}</ul></section>
      )}
    </article>
  );
}

function LogDetail({ history, titleOf }: { history: LearningDay[]; titleOf: (id: string) => string }) {
  return (
    <article className="stack learn-article" aria-label="Daily log">
      <h2 className="hero-title">Daily log</h2>
      <p className="lead">{history.length} {history.length === 1 ? "day" : "days"} saved, each with a real example.</p>
      {history.length === 0 && <p className="lbl">Nothing saved yet. Today's lesson saves when the Morning list loads.</p>}
      <ul className="plain stack tight">
        {history.slice(0, 60).map((d) => (
          <li key={d.day} className="log-row">
            <b>{d.day}</b> · {titleOf(d.lesson_id)}
            {d.example && <span className="lbl"><br />{d.symbol ? `${d.symbol}: ` : ""}{d.example}</span>}
          </li>
        ))}
      </ul>
    </article>
  );
}

function NotesDetail({ notes, onAdd, onDelete, error }: { notes: LearningNote[]; onAdd: (text: string) => Promise<void>; onDelete: (id: number) => void; error: string | null }) {
  const [text, setText] = useState("");
  return (
    <article className="stack learn-article" aria-label="My learning notes">
      <h2 className="hero-title">My learning notes</h2>
      <p className="lead">What you have learned from trading. Add one here, or tell the chat in the corner to record it.</p>
      <form className="note-form" onSubmit={(e) => { e.preventDefault(); const t = text.trim(); if (t) void onAdd(t).then(() => setText("")); }}>
        <input aria-label="New learning" placeholder="e.g. I lose money when I chase the first candle" value={text} maxLength={600} onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="btn btn-primary" disabled={!text.trim()}>Add</button>
      </form>
      {error && <p className="note down" role="alert">{error}</p>}
      {notes.length === 0 && <p className="lbl">Nothing recorded yet.</p>}
      <ul className="plain stack tight">
        {notes.map((n) => (
          <li key={n.id} className="note-row">
            <div>
              <p>{n.text}</p>
              <span className="lbl">{new Date(n.created_at).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}{n.symbol ? ` · ${n.symbol}` : ""}{n.source === "chat" ? " · from chat" : n.source === "autopilot" ? " · Autopilot" : n.source === "postmortem" ? " · Post-mortem" : ""}</span>
            </div>
            <button type="button" className="btn btn-sm" aria-label={`Delete note: ${n.text}`} onClick={() => onDelete(n.id)}>Delete</button>
          </li>
        ))}
      </ul>
    </article>
  );
}

export function Learn() {
  const view = usePoll<MorningView>("/api/morning", 60_000);
  const log = usePoll<LearningDay[]>("/api/learn", 300_000);
  const paper = usePoll<PaperView>("/api/paper", 60_000);
  const polledNotes = usePoll<LearningNote[]>("/api/learn/notes", 10_000);
  const [localNotes, setLocalNotes] = useState<LearningNote[] | null>(null);
  const [noteError, setNoteError] = useState<string | null>(null);
  useEffect(() => setLocalNotes(null), [polledNotes]);
  const notes = localNotes ?? polledNotes ?? [];
  const addNote = async (text: string) => {
    setNoteError(null);
    try {
      await sendJson<LearningNote>("POST", "/api/learn/notes", { text });
      setLocalNotes(await getJson<LearningNote[]>("/api/learn/notes"));
    } catch (e) {
      setNoteError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't save that. Try again.");
    }
  };
  const deleteNote = async (id: number) => {
    setNoteError(null);
    try {
      await request(`/api/learn/notes/${id}`, { method: "DELETE" });
      setLocalNotes(await getJson<LearningNote[]>("/api/learn/notes"));
    } catch {
      setNoteError("Couldn't delete that. Try again.");
    }
  };
  const [tag, setTag] = useState<Tag>("All");
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const [saved, setSaved] = useState<LearningDay | null>(null);
  const detailRef = useRef<HTMLDivElement>(null);
  const today = lessonOfTheDay(new Date());
  const todayExample = liveExample(today, view);

  // Save today's lesson and its example once; the server keeps the first one of the day.
  useEffect(() => {
    if (view === null) return;
    sendJson<LearningDay>("POST", "/api/learn/today", {
      lesson_id: today.id, symbol: todayExample?.symbol ?? null, example: todayExample?.text ?? "",
    }).then(setSaved, () => {});
  }, [view === null, todayExample?.symbol]); // eslint-disable-line react-hooks/exhaustive-deps

  const history = useMemo(() => {
    const rows = [...(saved ? [saved] : []), ...(log ?? []).filter((d) => d.day !== saved?.day)];
    return rows.sort((a, b) => b.day.localeCompare(a.day));
  }, [log, saved]);
  const titleOf = (id: string) => LESSONS.find((l) => l.id === id)?.title ?? id;

  const items: Item[] = useMemo(() => {
    const lessons: Item[] = LESSONS.map((l) => ({
      id: l.id, tag: l.topic, title: l.title, sub: l.summary, badge: l.id === today.id ? "Today" : undefined,
      search: `${l.title} ${l.summary} ${l.points.join(" ")} ${(CONCEPT[l.id] ?? []).join(" ")}`,
      detail: <LessonDetail lesson={l} today={l.id === today.id} example={liveExample(l, view)} />,
    }));
    const closed = [...(paper?.closed ?? [])].sort((a, b) => (b.closed_at ?? "").localeCompare(a.closed_at ?? "")).slice(0, 40);
    const learning: Item[] = [
      { id: "learn:notes", tag: "Learning", title: "My learning notes", sub: notes.length === 0 ? "Record what you learn here, or through the chat." : `${notes.length} saved. Newest: ${notes[0].text}`,
        search: `my learning notes ${notes.map((n) => n.text).join(" ")}`, detail: <NotesDetail notes={notes} onAdd={addNote} onDelete={deleteNote} error={noteError} /> },
      { id: "learn:scorecard", tag: "Learning", title: "Practice scorecard", sub: "Which kinds of trade have paid, and a rule idea.", search: "practice scorecard rule trades teach", detail: <TradeLessons /> },
      { id: "learn:record", tag: "Learning", title: "Track record", sub: "Win rate and R for the engine, you, and each setup.", search: "track record setups win rate", detail: <TrackRecord /> },
      { id: "learn:log", tag: "Learning", title: "Daily log", sub: `${history.length} ${history.length === 1 ? "day" : "days"} of lessons saved with real examples.`, search: "daily log history", detail: <LogDetail history={history} titleOf={titleOf} /> },
      ...closed.map((t): Item => ({
        id: `learn:trade:${t.id}`, tag: "Learning",
        title: `${t.symbol} · ${t.style === "swing" ? "Swing" : "Day"} ${t.side} · ${rLabel(t.r_multiple)}`,
        sub: `${END_LABEL[t.state]}${t.closed_at ? ` · ${new Date(t.closed_at).toLocaleDateString("en-US", { month: "short", day: "numeric" })}` : ""}`,
        tone: Number(t.r_multiple ?? 0) < 0 ? "down" : "up",
        search: `${t.symbol} ${t.state} ${t.style} ${t.side} practice trade review`,
        detail: <TradeDetail t={t} />,
      })),
    ];
    return [...lessons, ...learning];
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, paper, history, today.id, notes, noteError]);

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
                    {i.badge && <span className="chip today-chip">{i.badge}</span>}
                  </span>
                  <span className="learn-row-sub">{i.sub}</span>
                  <span className="learn-row-tag">{i.tag}</span>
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
