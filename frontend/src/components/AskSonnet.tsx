import { useEffect, useRef, useState } from "react";
import { ApiError, sendJson } from "../api/client";

type Turn = { role: "user" | "assistant"; content: string };

const STARTERS = ["Is this worth taking?", "What would make it fail?", "Where would you place the stop?"];

/** A chat with Sonnet about one stock. The server adds the stock's facts to every question. */
export function AskSonnet({ symbol, signalId }: { symbol: string; signalId?: number }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (turns.length === 0 && !busy) return; // not on first render: it would scroll the page to here
    end.current?.scrollIntoView?.({ block: "nearest" });
  }, [turns, busy]);

  const send = async (question: string) => {
    const q = question.trim();
    if (!q || busy) return;
    const next: Turn[] = [...turns, { role: "user", content: q }];
    setTurns(next);
    setText("");
    setError(null);
    setBusy(true);
    try {
      const r = await sendJson<{ reply: string }>("POST", "/api/chat", { symbol, signal_id: signalId ?? null, messages: next });
      setTurns([...next, { role: "assistant", content: r.reply }]);
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't reach Sonnet. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="chat" aria-label={`Ask Sonnet about ${symbol}`}>
      <div className="row">
        <h3 className="h">Ask Sonnet about {symbol}</h3>
        {turns.length > 0 && <button type="button" className="icon-btn" onClick={() => { setTurns([]); setError(null); }}>Clear</button>}
      </div>
      {turns.length === 0 && (
        <div className="starters">
          {STARTERS.map((s) => <button key={s} type="button" className="chip-btn" onClick={() => send(s)}>{s}</button>)}
        </div>
      )}
      <div className="chat-log" role="log" aria-live="polite">
        {turns.map((t, i) => <p key={i} className={`bubble ${t.role}`}>{t.content}</p>)}
        {busy && <p className="bubble assistant lbl">Thinking…</p>}
        <div ref={end} />
      </div>
      {error && <p className="note down" role="alert">{error}</p>}
      <form onSubmit={(e) => { e.preventDefault(); void send(text); }} className="chat-form">
        <input aria-label="Your question" placeholder={`Ask a follow-up about ${symbol}…`} value={text} maxLength={500}
          onChange={(e) => setText(e.target.value)} />
        <button type="submit" className="primary" disabled={busy || !text.trim()}>Send</button>
      </form>
      <p className="lbl note">Sonnet sees this stock's indicators and news, not your account. Decision support, not advice.</p>
    </section>
  );
}
