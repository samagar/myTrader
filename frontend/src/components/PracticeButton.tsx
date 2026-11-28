import { useState } from "react";
import { ApiError, sendJson, usePoll } from "../api/client";
import type { PaperView, SettingsView } from "../api/types";
import { sizeFor } from "./SizeIdea";

interface Props {
  symbol: string;
  side: "long" | "short";
  style: "day" | "swing";
  stop: string;
  target: string;
  source: "morning" | "trade_now" | "search";
  setup?: string | null;
  compact?: boolean;
  /** Let the owner type the share count. `entry` is the price the suggested size is worked out from. */
  askShares?: { entry: number };
}

/** Practice an idea with pretend money: filled at the live price, followed with real bars. */
export function PracticeButton({ symbol, side, style, stop, target, source, setup, compact, askShares }: Props) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const polled = usePoll<PaperView>("/api/paper", 30_000);
  const [latest, setLatest] = useState<PaperView | null>(null);
  const settings = usePoll<SettingsView>("/api/settings", 300_000);
  const account = latest ?? polled;
  const pct = Number(settings?.signals?.risk_per_trade_pct ?? NaN);
  const suggested = askShares && account && Number.isFinite(pct) ? sizeFor(Number(account.equity), Number(account.cash), pct, askShares.entry, Number(stop)).shares : 0;
  const [typed, setTyped] = useState<string | null>(null); // what the owner typed; until then the suggestion shows
  const shares = typed ?? (suggested > 0 ? String(suggested) : "");
  const count = Number(shares);
  const valid = !askShares || (Number.isInteger(count) && count >= 1);
  // practice trades already open in this stock, so the user sees it before adding another
  const existing = (latest ?? polled)?.open.filter((r) => r.symbol === symbol) ?? [];
  const go = async () => {
    setBusy(true);
    setMessage(null);
    try {
      const view = await sendJson<PaperView>("POST", "/api/paper/trade", { symbol, side, style, stop, target, source, setup: setup ?? null, again: existing.length > 0, ...(askShares ? { qty: count } : {}) });
      setLatest(view);
      const row = view.open.filter((r) => r.symbol === symbol).pop();
      setMessage({
        ok: true,
        text: row
          ? `Filled ${row.qty} shares at $${Number(row.entry).toFixed(2)}, risking $${Number(row.risk_usd).toFixed(0)}. Follow it under Trades.`
          : "Filled. Follow it under Trades.",
      });
    } catch (e) {
      setMessage({ ok: false, text: e instanceof ApiError ? e.messages.join(" ") : "Couldn't place the practice trade. Try again." });
    } finally {
      setBusy(false);
    }
  };
  const cost = askShares && valid ? count * askShares.entry : 0;
  const risk = askShares && valid ? count * Math.abs(askShares.entry - Number(stop)) : 0;
  const label = askShares ? (existing.length ? "Place another practice order" : "Place practice order")
    : existing.length ? (compact ? "Add another" : "Practice again") : compact ? "Practice" : "Practice this";
  return (
    <div className="practice-action">
      {existing.length > 0 && (
        <p className="practice-have" role="status">
          <b>✓ Added in Practice</b>
          {existing.map((r) => (
            <span key={r.id}>
              {" "}{r.qty} {r.side === "short" ? "short" : "long"} at ${Number(r.entry).toFixed(2)}, stop ${Number(r.stop).toFixed(2)}, target ${Number(r.target).toFixed(2)}
              {r.pnl !== null && <> ({Number(r.pnl) >= 0 ? "+" : "−"}${Math.abs(Number(r.pnl)).toFixed(2)})</>}.
            </span>
          ))}
        </p>
      )}
      {askShares && (
        <div className="shares-row">
          <label className="lbl tr-cap" htmlFor={`shares-${symbol}`}>Shares</label>
          <input id={`shares-${symbol}`} type="number" min={1} step={1} inputMode="numeric" value={shares} onChange={(e) => setTyped(e.target.value)} />
          <button type="button" className="btn btn-sm btn-primary" onClick={go} disabled={busy || !valid} title={existing.length ? "Adds a separate practice trade in the same stock. Pretend money, live price." : "Pretend money, live price"}>{busy ? "Filling…" : label}</button>
          <span className="lbl shares-note">{suggested > 0 ? `Suggested ${suggested}` : "Enter a share count"}{valid && count > 0 ? ` · $${cost.toFixed(0)} in · risk $${risk.toFixed(0)}` : ""}</span>
        </div>
      )}
      {!askShares && <button type="button" className={compact && !existing.length ? "primary" : undefined} onClick={go} disabled={busy || !valid} title={existing.length ? "Adds a separate practice trade in the same stock" : "Pretend money, live price"}>{busy ? "Filling…" : label}</button>}
      {!compact && !askShares && <span className="lbl"> Pretend money, live price</span>}
      {message && <p className={`note ${message.ok ? "up" : "down"}`} role="status">{message.text}</p>}
    </div>
  );
}
