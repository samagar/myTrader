import { Fragment, useEffect, useState } from "react";
import { SearchField } from "./SearchField";
import { usePoll } from "../api/client";
import type { NewsItem } from "../api/types";

function ago(iso: string): string {
  const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (m < 60) return `${m}m`;
  if (m < 1440) return `${Math.round(m / 60)}h`;
  return `${Math.round(m / 1440)}d`;
}

const FEEDS = [
  { id: "world", label: "World" },
  { id: "us", label: "US" },
  { id: "financial", label: "Financial" },
  { id: "mine", label: "My stocks" },
] as const;
type Feed = (typeof FEEDS)[number]["id"];
const LABEL = Object.fromEntries(FEEDS.map((f) => [f.id, f.label])) as Record<Feed, string>;

const READ_KEY = "mytrader.newsRead";
const idOf = (n: NewsItem) => n.id ?? n.url;
function loadRead(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(READ_KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

const CheckIcon = () => (
  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
);
const UndoIcon = () => (
  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 14L4 9l5-5" /><path d="M4 9h10a6 6 0 010 12h-3" /></svg>
);
const OpenIcon = () => (
  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M7 17L17 7M9 7h8v8" /></svg>
);

function Card({ n, read, onRead, compact }: { n: NewsItem; read: boolean; onRead: (id: string, on: boolean) => void; compact: boolean }) {
  return (
    <article className={`ncard${n.image ? " has-img" : ""}`} data-cat={n.category} data-read={read}>
      <div className="ncard-top">
        <span className="tickers">
          {n.category && <span className="cat-tag" data-cat={n.category}>{LABEL[n.category]}</span>}
          {(n.symbols ?? []).slice(0, 3).map((s) => <b key={s}>{s}</b>)}
        </span>
        <span className="lbl">{n.source} · {ago(n.ts)}</span>
      </div>
      <h3 className="ncard-title">{n.title}</h3>
      {n.summary && <p className="ncard-sub">{n.summary}</p>}
      <div className="ncard-foot">
        {(n.symbols ?? []).length > 0 ? (
          <span className="chips">
            {n.catalyst && <span className="lean">{n.catalyst}</span>}
            <span className={`lean ${n.lean}`}>{n.lean}</span>
          </span>
        ) : <span />}
        <span className="ncard-actions">
          <button type="button" className={`btn btn-sm${compact ? " icon-only" : ""}`} onClick={() => onRead(idOf(n), !read)}
            aria-label={`${read ? "Mark unread" : "Mark read"}: ${n.title}`} title={read ? "Mark unread" : "Mark read"}>
            {compact ? (read ? <UndoIcon /> : <CheckIcon />) : read ? "↺ Unread" : "✓ Read"}
          </button>
          <a className={`know btn btn-sm btn-primary${compact ? " icon-only" : ""}`} href={n.url} target="_blank" rel="noopener noreferrer"
            onClick={() => onRead(idOf(n), true)} aria-label={`Know more: ${n.title}`} title="Know more">
            {compact ? <OpenIcon /> : "Know more ↗"}
          </a>
        </span>
      </div>
      {n.image && <img className="ncard-img" src={n.image} alt="" loading="lazy" referrerPolicy="no-referrer" onError={(e) => { (e.currentTarget.parentElement as HTMLElement).classList.remove("has-img"); e.currentTarget.remove(); }} />}
    </article>
  );
}

export function NewsDrawer({ onClose }: { onClose: () => void }) {
  const [feeds, setFeeds] = useState<Feed[]>(["us", "financial"]);
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [days, setDays] = useState(30);
  const [top, setTop] = useState(false); // only each tag's five biggest stories of the last 24 hours
  useEffect(() => {
    const t = setTimeout(() => setTerm(text.trim()), 300);
    return () => clearTimeout(t);
  }, [text]);
  const searching = term.length > 0;
  const topMode = top && !searching;
  const path = searching ? `/api/news/search?q=${encodeURIComponent(term)}&days=${days}` : `/api/news?feeds=${feeds.join(",")}${topMode ? "&top=5" : ""}`;
  const toggle = (id: Feed) => setFeeds((cur) => (cur.includes(id) ? (cur.length > 1 ? cur.filter((f) => f !== id) : cur) : [...cur, id]));
  const items = usePoll<NewsItem[]>(path, 60_000);
  const [big, setBig] = useState(false);
  const [read, setRead] = useState<string[]>(loadRead);
  const [showRead, setShowRead] = useState(false);
  const mark = (id: string, on: boolean) =>
    setRead((cur) => {
      const next = on ? (cur.includes(id) ? cur : [...cur, id].slice(-600)) : cur.filter((x) => x !== id);
      try { localStorage.setItem(READ_KEY, JSON.stringify(next)); } catch { /* storage may be blocked */ }
      return next;
    });
  const readSet = new Set(read);
  const hidden = (items ?? []).filter((n) => readSet.has(idOf(n))).length;
  const visible = (items ?? []).filter((n) => showRead || !readSet.has(idOf(n)));
  useEffect(() => {
    if (!big) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setBig(false); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [big]);
  const controls = (
    <>
      <div className="news-controls">
      <div className="news-search">
        <SearchField label={big ? "Search news (large view)" : "Search news"} placeholder="Search saved news: ticker, word…" value={text} onValue={setText} />
        {searching && (
          <select aria-label="How far back" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            <option value={7}>7 days</option><option value={30}>30 days</option><option value={90}>90 days</option>
          </select>
        )}
      </div>
      <div className="news-filters" role="group" aria-label="News feeds">
        {FEEDS.map((f) => (
          <button key={f.id} type="button" className="chip-button" data-cat={f.id} aria-pressed={feeds.includes(f.id)} onClick={() => toggle(f.id)}>{f.label}</button>
        ))}
        <button type="button" className="chip-button top5" aria-pressed={top} onClick={() => setTop(!top)}
          title="Each tag's five biggest stories of the last 24 hours. A story covered by several outlets ranks higher.">Top 5 today</button>
      </div>
      </div>
      {searching && <p className="lbl sub">Saved headlines, kept for 90 days.</p>}
      <div className="ncards">
        {items === null && <p className="lbl">Loading…</p>}
        {items?.length === 0 && <p className="lbl">{searching ? "Nothing saved matches." : "No recent headlines."}</p>}
        {items && items.length > 0 && visible.length === 0 && <p className="lbl">You're all caught up.</p>}
        {visible.map((n, i) => (
          <Fragment key={idOf(n)}>
            {topMode && n.category && n.category !== visible[i - 1]?.category && <h3 className="news-group">{LABEL[n.category]} · top 5 today</h3>}
            <Card n={n} read={readSet.has(idOf(n))} onRead={mark} compact={!big} />
          </Fragment>
        ))}
      </div>
      {hidden > 0 && (
        <button type="button" className="btn btn-sm read-toggle" onClick={() => setShowRead(!showRead)}>
          {showRead ? `Hide ${hidden} read` : `${hidden} read hidden · Show`}
        </button>
      )}
    </>
  );
  return (
    <>
      <aside className="drawer" aria-label="News">
        <div className="drawer-head">
          <h2>News</h2>
          <span className="row-gap">
            <button type="button" className="icon-btn expand-btn" onClick={() => setBig(true)} aria-label="Expand news" title="Open large view">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7" /></svg>
            </button>
            <button type="button" className="icon-btn" onClick={onClose} aria-label="Collapse news">⟩</button>
          </span>
        </div>
        {!big && controls}
      </aside>
      {big && (
        <div className="modal-back" role="presentation" onClick={() => setBig(false)}>
          <section className="modal news-big" role="dialog" aria-modal="true" aria-label="News, large view" onClick={(e) => e.stopPropagation()}>
            <div className="row top">
              <h2>News</h2>
              <button type="button" className="icon-btn" onClick={() => setBig(false)} aria-label="Close large view">Close ✕</button>
            </div>
            {controls}
          </section>
        </div>
      )}
    </>
  );
}
