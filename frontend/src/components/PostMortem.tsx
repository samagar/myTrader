import { useEffect, useState } from "react";
import { ApiError, sendJson } from "../api/client";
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

/** Opened from the Autopilot page after the close: what went wrong, why, what we learned, what to change. */
export function PostMortemModal({ onClose }: { onClose: () => void }) {
  const [view, setView] = useState<PostMortemView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let live = true;
    sendJson<PostMortemView>("POST", "/api/postmortem/run", {}).then(
      (v) => live && setView(v),
      (e) => live && setError(e instanceof ApiError ? e.messages.join(" ") : "The post-mortem did not run. Try again."),
    );
    return () => { live = false; };
  }, []);

  const save = async () => {
    setSaving(true);
    try {
      await sendJson("POST", "/api/postmortem/save", {});
      setSaved(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Could not save. Try again.");
    } finally {
      setSaving(false);
    }
  };

  const a = view?.advice;
  return (
    <div className="modal-back" role="presentation" onClick={onClose}>
      <section className="modal narrow pm" role="dialog" aria-modal="true" aria-label="Post-mortem" onClick={(e) => e.stopPropagation()}>
        <div className="row top">
          <h2 className="signal-title">Post-mortem</h2>
          <button type="button" className="icon-btn" onClick={onClose}>Close</button>
        </div>
        {!view && !error && <p className="lbl">Replaying the closed trades and asking Sonnet…</p>}
        {error && <p className="note down" role="alert">{error}</p>}
        {view && a && (
          <>
            <p className="lbl">{view.summary.n} closed trades, <span className={`num ${isNegative(view.summary.total) ? "down" : "up"}`}>{formatMoney(view.summary.total, { signed: true, cents: false })}</span> in total.</p>
            <Bullets title="What went wrong" items={a.went_wrong} />
            <Bullets title="Why" items={a.why} />
            <Bullets title="What we learned" items={a.learnings} />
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
            <div className="row-gap">
              <button type="button" className="btn btn-sm btn-primary" disabled={saving || saved} onClick={save}>{saved ? "Saved to Learnings" : saving ? "Saving…" : "Save to Learnings"}</button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
