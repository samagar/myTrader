import { useState } from "react";
import { ApiError, sendJson, usePoll } from "../api/client";
import type { PaperView } from "../api/types";

interface Props {
  symbol: string;
  side: "long" | "short";
  style: "day" | "swing";
  stop: string;
  target: string;
  source: "morning" | "trade_now" | "search";
  setup?: string | null;
  compact?: boolean;
}

/** Practice an idea with pretend money: filled at the live price, followed with real bars. */
export function PracticeButton({ symbol, side, style, stop, target, source, setup, compact }: Props) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const polled = usePoll<PaperView>("/api/paper", 30_000);
  const [latest, setLatest] = useState<PaperView | null>(null);
  // practice trades already open in this stock, so the user sees it before adding another
  const existing = (latest ?? polled)?.open.filter((r) => r.symbol === symbol) ?? [];
  const go = async () => {
    setBusy(true);
    setMessage(null);
    try {
      const view = await sendJson<PaperView>("POST", "/api/paper/trade", { symbol, side, style, stop, target, source, setup: setup ?? null, again: existing.length > 0 });
      setLatest(view);
      const row = view.open.filter((r) => r.symbol === symbol).pop();
      setMessage({
        ok: true,
        text: row
          ? `Filled ${row.qty} shares at $${Number(row.entry).toFixed(2)}, risking $${Number(row.risk_usd).toFixed(0)}. Follow it under Trades booked.`
          : "Filled. Follow it under Trades booked.",
      });
    } catch (e) {
      setMessage({ ok: false, text: e instanceof ApiError ? e.messages.join(" ") : "Couldn't place the practice trade. Try again." });
    } finally {
      setBusy(false);
    }
  };
  const label = existing.length ? (compact ? "Add another" : "Practice again") : compact ? "Practice" : "Practice this";
  return (
    <div className="practice-action">
      {existing.length > 0 && (
        <p className="practice-have" role="status">
          <b>✓ In practice already</b>
          {existing.map((r) => (
            <span key={r.id}>
              {" "}{r.qty} {r.side === "short" ? "short" : "long"} at ${Number(r.entry).toFixed(2)}, stop ${Number(r.stop).toFixed(2)}, target ${Number(r.target).toFixed(2)}
              {r.pnl !== null && <> ({Number(r.pnl) >= 0 ? "+" : "−"}${Math.abs(Number(r.pnl)).toFixed(2)})</>}.
            </span>
          ))}
        </p>
      )}
      <button type="button" className={compact && !existing.length ? "primary" : undefined} onClick={go} disabled={busy} title={existing.length ? "Adds a separate practice trade in the same stock" : "Pretend money, live price"}>{busy ? "Filling…" : label}</button>
      {!compact && <span className="lbl"> Pretend money, live price</span>}
      {message && <p className={`note ${message.ok ? "up" : "down"}`} role="status">{message.text}</p>}
    </div>
  );
}
