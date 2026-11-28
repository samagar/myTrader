import { useEffect, useRef, useState } from "react";
import { SideSheet } from "./SideSheet";
import { ApiError, getJson, sendJson } from "../api/client";
import type { PostMortemView } from "../api/types";
import { formatMoney, isNegative } from "../lib/format";

function Bullets({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <section className="pm-block">
      <h3>{title}</h3>
      <ul>{items.map((t) => <li key={t}>{t}</li>)}</ul>
    </section>
  );
}

/** Opened after the close: what did not go well, why, what to learn, and what to change. It only reads
 *  the day; nothing is saved and no rule changes. */
export function PostMortemDrawer({ onClose }: { onClose: () => void }) {
  const [view, setView] = useState<PostMortemView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const started = useRef(false); // one review per opening, even when the page mounts twice in development

  const run = (force: boolean) => {
    setBusy(true);
    setError(null);
    return sendJson<PostMortemView>("POST", `/api/postmortem/run${force ? "?force=true" : ""}`, {}).then(
      (v) => setView(v),
      (e) => setError(e instanceof ApiError ? e.messages.join(" ") : "The post-mortem did not run. Try again."),
    ).finally(() => setBusy(false));
  };

  // Show the review already kept; only ask Sonnet when there is none.
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    getJson<PostMortemView | null>("/api/postmortem/latest").catch(() => null).then((kept) => {
      if (kept && kept.advice) setView(kept); else void run(false);
    });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const a = view?.advice;
  return (
    <SideSheet title="Post-mortem" onClose={onClose}>
      {!view && !error && <p className="lbl">{busy ? "Replaying the closed trades and asking Sonnet…" : "Looking for today's review…"}</p>}
      {error && <p className="note down" role="alert">{error}</p>}
      {view && a && (
        <>
          <p className="lbl pm-when">
            {view.ran_at ? `Reviewed ${new Date(view.ran_at).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}${view.cached ? " (kept, not asked again)" : ""}. ` : ""}
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run(true)}>{busy ? "Running…" : "Run again"}</button>
          </p>
          <p className="lbl">{view.summary.n} closed trades, <span className={`num ${isNegative(view.summary.total) ? "down" : "up"}`}>{formatMoney(view.summary.total, { signed: true, cents: false })}</span> in total.</p>
          <Bullets title="What did not go well" items={a.went_wrong} />
          <Bullets title="Why" items={a.why} />
          <Bullets title="What to learn" items={a.learnings} />
          <section className="pm-block">
            <h3>Suggested changes</h3>
            {a.suggestions.length === 0 && <p className="lbl">None supported by the trades so far.</p>}
            <ul>
              {a.suggestions.map((s) => (
                <li key={s.change}>
                  <b>{s.change}</b>
                  <div className="lbl">{s.goal === "losses" ? "Cuts losses" : "Raises profit"} · {s.confidence} confidence · {s.evidence}</div>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </SideSheet>
  );
}
