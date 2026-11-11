import { useState } from "react";
import { ApiError, sendJson } from "../api/client";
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
  const go = async () => {
    setBusy(true);
    setMessage(null);
    try {
      const view = await sendJson<PaperView>("POST", "/api/paper/trade", { symbol, side, style, stop, target, source, setup: setup ?? null });
      const row = view.open.find((r) => r.symbol === symbol);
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
  return (
    <div className="practice-action">
      <button type="button" className={compact ? "primary" : undefined} onClick={go} disabled={busy} title="Pretend money, live price">{busy ? "Filling…" : compact ? "Practice" : "Practice this"}</button>
      {!compact && <span className="lbl"> Pretend money, live price</span>}
      {message && <p className={`note ${message.ok ? "up" : "down"}`} role="status">{message.text}</p>}
    </div>
  );
}
