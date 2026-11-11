import { useEffect, useRef, useState } from "react";
import { ApiError, sendJson } from "../api/client";
import type { LearningNote } from "../api/types";

interface Turn { role: "user" | "assistant" | "notice"; content: string; saved?: LearningNote[] }

const STARTERS: Record<string, string[]> = {
  trade: ["Which of today's ideas looks strongest?", "Review my open practice trades", "What would make a day trade fail?"],
  booked: ["How are my trades doing today?", "What should I take from my closed trades?"],
  portfolio: ["Am I too concentrated?", "What should I watch in my positions?"],
  learn: ["What have my practice trades taught me?", "Explain RSI simply", "Record a learning: wait for the first 15 minutes"],
  settings: ["How should I set my loss limit?", "Explain the 0.5% sizing rule"],
};
const KEY = "mytrader.chat";

function load(): Turn[] {
  try {
    const v = JSON.parse(sessionStorage.getItem(KEY) ?? "[]");
    return Array.isArray(v) ? v.filter((t) => t && typeof t.content === "string" && ["user", "assistant", "notice"].includes(t.role)).slice(-60) : [];
  } catch {
    return [];
  }
}

/** Sonnet, always one click away in the bottom-right corner. Ask about your trades, what you have
 *  learned, the stock you are looking at, or anything else. Learnings you ask it to record, or save
 *  yourself, go to the Learn tab. */
export function ChatDock({ tab, symbol }: { tab: string; symbol: string | null }) {
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState<Turn[]>(load);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<{ index: number; text: string } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    try { sessionStorage.setItem(KEY, JSON.stringify(turns.slice(-60))); } catch { /* storage may be blocked */ }
  }, [turns]);
  useEffect(() => {
    if (open) {
      end.current?.scrollIntoView?.({ block: "nearest" });
      input.current?.focus();
    }
  }, [open, turns, busy, draft]);
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open]);

  const saveNote = async (content: string, sym: string | null) => {
    const note = await sendJson<LearningNote>("POST", "/api/learn/notes", { text: content, symbol: sym });
    return note;
  };

  const send = async (question: string) => {
    const q = question.trim();
    if (!q || busy) return;
    setText("");
    setError(null);
    const command = /^\/learn\s+(.+)$/is.exec(q);
    if (command) {
      setTurns((t) => [...t, { role: "user", content: q }]);
      try {
        const note = await saveNote(command[1], symbol);
        setTurns((t) => [...t, { role: "notice", content: "Saved to your learnings.", saved: [note] }]);
      } catch (e) {
        setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't save that. Try again.");
      }
      return;
    }
    const next: Turn[] = [...turns, { role: "user", content: q }];
    setTurns(next);
    setBusy(true);
    try {
      const talk = next.filter((t) => t.role !== "notice").map((t) => ({ role: t.role, content: t.content }));
      const r = await sendJson<{ reply: string; saved: LearningNote[] }>("POST", "/api/chat", { symbol, messages: talk });
      setTurns([...next, { role: "assistant", content: r.reply, saved: r.saved }]);
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't reach Sonnet. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const saveDraft = async () => {
    if (!draft || !draft.text.trim()) return;
    try {
      const note = await saveNote(draft.text, symbol);
      setTurns((t) => t.map((x, i) => (i === draft.index ? { ...x, saved: [...(x.saved ?? []), note] } : x)));
      setDraft(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't save that. Try again.");
    }
  };

  const starters = symbol ? [`Is ${symbol} worth taking?`, "What would make it fail?", "Where would you place the stop?"] : (STARTERS[tab] ?? STARTERS.trade);
  const clip = (s: string) => (s.length <= 280 ? s : `${s.slice(0, 277).trimEnd()}…`);

  return (
    <div className="chatdock">
      {open && (
        <section className="chatdock-panel" role="dialog" aria-label="Ask Sonnet">
          <header className="chatdock-head">
            <div>
              <b>Ask Sonnet</b>
              <span className="lbl">{symbol ? `Looking at ${symbol}` : "Your trades, learnings, or anything"}</span>
            </div>
            <span className="row-gap">
              {turns.length > 0 && <button type="button" className="btn btn-sm" onClick={() => { setTurns([]); setError(null); setDraft(null); }}>Clear</button>}
              <button type="button" className="btn btn-sm icon-only" onClick={() => setOpen(false)} aria-label="Close chat">✕</button>
            </span>
          </header>
          <div className="chatdock-log" role="log" aria-live="polite">
            {turns.length === 0 && (
              <div className="chatdock-hello">
                <p>Hi. Ask about today's ideas, your open trades, or what you have learned. Say "record a learning: …" (or type <code>/learn …</code>) and I'll save it to the Learn tab.</p>
                <div className="starters">{starters.map((s) => <button key={s} type="button" className="chip-btn" onClick={() => void send(s)}>{s}</button>)}</div>
              </div>
            )}
            {turns.map((t, i) => (
              <div key={i} className={`chatdock-msg ${t.role}`}>
                <p className={`bubble ${t.role === "user" ? "user" : "assistant"}`}>{t.content}</p>
                {t.saved?.map((n) => <span key={n.id} className="saved-chip" title={n.text}>✓ Saved to Learning</span>)}
                {t.role === "assistant" && (draft?.index === i ? (
                  <div className="chatdock-draft">
                    <textarea aria-label="Learning to save" value={draft.text} maxLength={600} rows={3} onChange={(e) => setDraft({ index: i, text: e.target.value })} />
                    <span className="row-gap">
                      <button type="button" className="btn btn-sm btn-primary" onClick={() => void saveDraft()}>Save learning</button>
                      <button type="button" className="btn btn-sm" onClick={() => setDraft(null)}>Cancel</button>
                    </span>
                  </div>
                ) : (
                  <button type="button" className="chatdock-save" onClick={() => setDraft({ index: i, text: clip(t.content) })}>💡 Save as learning</button>
                ))}
              </div>
            ))}
            {busy && <p className="bubble assistant lbl">Thinking…</p>}
            <div ref={end} />
          </div>
          {error && <p className="note down" role="alert">{error}</p>}
          <form className="chatdock-form" onSubmit={(e) => { e.preventDefault(); void send(text); }}>
            <input ref={input} aria-label="Your message" placeholder={symbol ? `Ask about ${symbol}…` : "Ask anything, or /learn …"} value={text} maxLength={500} onChange={(e) => setText(e.target.value)} />
            <button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>Send</button>
          </form>
          <p className="lbl chatdock-note">Sonnet sees your practice trades and your open positions as symbol and percent only, never dollar amounts or account numbers. Decision support, not advice.</p>
        </section>
      )}
      <button type="button" className="chatdock-fab" aria-expanded={open} aria-label={open ? "Close chat" : "Ask Sonnet"} onClick={() => setOpen((o) => !o)}>
        {open ? (
          <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
        ) : (
          <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 01-11.6 7.1L4 20l1-4.6A8 8 0 1121 12z" /><path d="M9 11h6M9 14.5h3.5" /></svg>
        )}
      </button>
    </div>
  );
}
