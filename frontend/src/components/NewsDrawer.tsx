import { useEffect, useState } from "react";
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

function Card({ n }: { n: NewsItem }) {
  return (
    <article className="ncard" data-cat={n.category}>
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
        <span className="chips">
          {n.catalyst && <span className="lean">{n.catalyst}</span>}
          <span className={`lean ${n.lean}`}>{n.lean}</span>
        </span>
        <a className="know" href={n.url} target="_blank" rel="noopener noreferrer">Know more ↗</a>
      </div>
    </article>
  );
}

export function NewsDrawer({ onClose }: { onClose: () => void }) {
  const [feeds, setFeeds] = useState<Feed[]>(["us", "financial"]);
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [days, setDays] = useState(30);
  useEffect(() => {
    const t = setTimeout(() => setTerm(text.trim()), 300);
    return () => clearTimeout(t);
  }, [text]);
  const searching = term.length > 0;
  const path = searching ? `/api/news/search?q=${encodeURIComponent(term)}&days=${days}` : `/api/news?feeds=${feeds.join(",")}`;
  const toggle = (id: Feed) => setFeeds((cur) => (cur.includes(id) ? (cur.length > 1 ? cur.filter((f) => f !== id) : cur) : [...cur, id]));
  const items = usePoll<NewsItem[]>(path, 60_000);
  return (
    <aside className="drawer" aria-label="News">
      <div className="drawer-head">
        <h2>News</h2>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Collapse news">⟩</button>
      </div>
      <div className="news-search">
        <SearchField label="Search news" placeholder="Search saved news: ticker, word…" value={text} onValue={setText} />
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
      </div>
      {searching ? <p className="lbl sub">Saved headlines, kept for 90 days.</p> : <p className="lbl sub">World and US news come from public feeds, financial from market wires. Tags come from the wording, not AI.</p>}
      <div className="ncards">
        {items === null && <p className="lbl">Loading…</p>}
        {items?.length === 0 && <p className="lbl">{searching ? "Nothing saved matches." : "No recent headlines."}</p>}
        {items?.map((n) => <Card key={n.id ?? n.url} n={n} />)}
      </div>
    </aside>
  );
}
