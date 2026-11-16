import { useEffect, useRef, useState } from "react";
import { ApiError, getJson, sendJson } from "../api/client";
import type { PostMortemView, RuleChange, RulesView } from "../api/types";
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

interface Turn { role: "user" | "assistant"; content: string; proposals?: RuleChange[] }

/** Opened from the Autopilot page after the close: what went wrong, why, what we learned, and what to change.
 *  Nothing changes unless the owner presses Apply on a proposal. */
export function PostMortemModal({ onClose }: { onClose: () => void }) {
  const [view, setView] = useState<PostMortemView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [applied, setApplied] = useState<Record<string, string>>({}); // rule key -> value now in force
  const [skipped, setSkipped] = useState<Set<string>>(new Set());
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [asking, setAsking] = useState(false);
  const [rules, setRules] = useState<RulesView | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const started = useRef(false); // one review per opening, even when the page mounts twice in development
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    sendJson<PostMortemView>("POST", "/api/postmortem/run", {}).then(
      setView,
      (e) => setError(e instanceof ApiError ? e.messages.join(" ") : "The post-mortem did not run. Try again."),
    );
  }, []);
  useEffect(() => { end.current?.scrollIntoView?.({ block: "nearest" }); }, [turns, asking]);

  const fail = (e: unknown, fallback: string) => setError(e instanceof ApiError ? e.messages.join(" ") : fallback);

  const save = async () => {
    setSaving(true);
    try {
      await sendJson("POST", "/api/postmortem/save", {});
      setSaved(true);
    } catch (e) {
      fail(e, "Could not save. Try again.");
    } finally {
      setSaving(false);
    }
  };

  const apply = async (c: RuleChange, why: string) => {
    setError(null);
    try {
      const r = await sendJson<RulesView>("POST", "/api/autopilot/rules", { key: c.key, value: c.value, reason: why });
      setApplied((a) => ({ ...a, [c.key]: c.to }));
      setRules(r);
    } catch (e) {
      fail(e, "That rule could not be changed.");
    }
  };

  const ask = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = text.trim();
    if (!q || asking) return;
    const next: Turn[] = [...turns, { role: "user", content: q }];
    setTurns(next);
    setText("");
    setAsking(true);
    setError(null);
    try {
      const r = await sendJson<{ reply: string; proposals: RuleChange[] }>("POST", "/api/postmortem/chat", {
        messages: next.map((t) => ({ role: t.role, content: t.content })),
      });
      setTurns([...next, { role: "assistant", content: r.reply, proposals: r.proposals }]);
    } catch (err) {
      fail(err, "Sonnet did not answer. Try again.");
    } finally {
      setAsking(false);
    }
  };

  const loadRules = async () => { if (!rules) setRules(await getJson<RulesView>("/api/autopilot/rules").catch(() => null)); };

  const proposal = (c: RuleChange, why: string) => {
    const key = `${c.key}:${c.value}`;
    if (applied[c.key] === c.to) return <span className="up">Applied: {c.to}</span>;
    if (skipped.has(key)) return <span className="lbl">Skipped</span>;
    return (
      <span className="row-gap">
        <button type="button" className="btn btn-sm btn-primary" onClick={() => apply(c, why)}>Apply: {c.label} {c.from ? `${c.from} → ` : "→ "}{c.to}</button>
        <button type="button" className="btn btn-sm" onClick={() => setSkipped((s) => new Set(s).add(key))}>Skip</button>
      </span>
    );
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
              <p className="lbl">Nothing changes unless you apply it.</p>
              {a.suggestions.length === 0 && <p className="lbl">None supported by the trades so far.</p>}
              <ul>
                {a.suggestions.map((s) => (
                  <li key={s.change}>
                    <b>{s.change}</b>
                    <div className="lbl">{s.goal === "losses" ? "Cuts losses" : "Raises profit"} · {s.confidence} confidence · {s.evidence}</div>
                    <div>{s.rule ? proposal(s.rule, s.change) : <span className="lbl">Not a setting yet: save it to Learnings, or ask below.</span>}</div>
                  </li>
                ))}
              </ul>
            </section>

            <section className="pm-block">
              <h3>Talk it over</h3>
              <ul className="pm-chat plain" aria-label="Conversation">
                {turns.map((t, i) => (
                  <li key={i} className={t.role}>
                    <div>{t.content}</div>
                    {t.proposals?.map((c) => <div key={c.key + c.value} className="pm-prop"><span className="lbl">{c.reason}</span> {proposal(c, c.reason ?? t.content)}</div>)}
                  </li>
                ))}
                {asking && <li className="assistant lbl">Thinking…</li>}
              </ul>
              <div ref={end} />
              <form className="pm-ask" onSubmit={ask}>
                <input aria-label="Ask about this review" placeholder="Ask why, or tell it what you would change" value={text} maxLength={500} onChange={(e) => setText(e.target.value)} />
                <button type="submit" className="btn btn-sm" disabled={asking || !text.trim()}>Send</button>
              </form>
            </section>

            <div className="row-gap">
              <button type="button" className="btn btn-sm btn-primary" disabled={saving || saved} onClick={save}>{saved ? "Saved to Learnings" : saving ? "Saving…" : "Save to Learnings"}</button>
            </div>

            <details className="pm-more" onToggle={loadRules}>
              <summary>Rules in force</summary>
              {!rules && <p className="lbl">Loading…</p>}
              <ul className="plain pm-rulelist">
                {rules?.rules.map((r) => <li key={r.key}><span>{r.label}</span> <b className={r.changed ? "up" : ""}>{r.value}</b></li>)}
              </ul>
            </details>
          </>
        )}
      </section>
    </div>
  );
}
