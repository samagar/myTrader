import { usePoll } from "../api/client";
import type { NewsItem } from "../api/types";

function ago(iso: string): string {
  const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (m < 60) return `${m}m ago`;
  if (m < 1440) return `${Math.round(m / 60)}h ago`;
  return `${Math.round(m / 1440)}d ago`;
}

export function NewsDrawer({ onClose }: { onClose: () => void }) {
  const items = usePoll<NewsItem[]>("/api/news", 60_000);
  return (
    <aside className="drawer" aria-label="News">
      <div className="row">
        <h2>News</h2>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close news">Close</button>
      </div>
      <p className="lbl">Your watchlist, holdings and today's picks. Tags come from the wording, not AI.</p>
      {items === null && <p className="lbl">Loading…</p>}
      {items?.length === 0 && <p className="lbl">No recent headlines.</p>}
      {items?.slice(0, 40).map((n) => (
        <article key={n.id ?? n.url} className="news-item">
          <a href={n.url} target="_blank" rel="noopener noreferrer">{n.title}</a>
          <span className="meta">
            {(n.symbols ?? []).slice(0, 3).map((s) => <b key={s}>{s}</b>)}
            {n.catalyst && <span>{n.catalyst}</span>}
            <span className={`lean ${n.lean}`}>{n.lean}</span>
            <span>{n.source} · {ago(n.ts)}</span>
          </span>
        </article>
      ))}
    </aside>
  );
}
