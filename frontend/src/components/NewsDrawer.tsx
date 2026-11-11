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

function Card({ n }: { n: NewsItem }) {
  return (
    <article className="ncard">
      <div className="ncard-top">
        <span className="tickers">{(n.symbols ?? []).slice(0, 3).map((s) => <b key={s}>{s}</b>)}</span>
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
  const [tab, setTab] = useState<"trending" | "watch">("trending");
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [days, setDays] = useState(30);
  useEffect(() => {
    const t = setTimeout(() => setTerm(text.trim()), 300);
    return () => clearTimeout(t);
  }, [text]);
  const searching = term.length > 0;
  const path = searching ? `/api/news/search?q=${encodeURIComponent(term)}&days=${days}` : `/api/news?scope=${tab}`;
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
      <div className="pills" role="tablist" aria-label="News feed">
        {(["trending", "watch"] as const).map((t) => (
          <button key={t} type="button" role="tab" className="pill-tab" aria-selected={tab === t} onClick={() => setTab(t)}>
            {t === "trending" ? "Trending" : "My stocks"}
          </button>
        ))}
      </div>
      {searching ? <p className="lbl sub">Saved headlines, kept for 90 days.</p> : <p className="lbl sub">{tab === "trending" ? "What the market is reading now." : "Your watchlist, holdings and today's picks."} Tags come from the wording, not AI.</p>}
      <div className="ncards">
        {items === null && <p className="lbl">Loading…</p>}
        {items?.length === 0 && <p className="lbl">{searching ? "Nothing saved matches." : "No recent headlines."}</p>}
        {items?.map((n) => <Card key={n.id ?? n.url} n={n} />)}
      </div>
    </aside>
  );
}
