import type { Guard } from "../api/types";
import { formatMoney } from "../lib/format";

const TITLES: Record<Guard["state"], string> = {
  open: "Open for signals",
  a_plus_only: "A+ signals only",
  paused: "No new signals today",
  unknown: "Loss limit unknown",
  stale: "No new signals: data is out of date",
};

export function GuardBar({ guard }: { guard: Guard | null }) {
  if (!guard) return null;
  const notes = [...guard.reasons, ...(guard.time_warning ? [guard.time_warning] : [])];
  return (
    <section className="guard" data-state={guard.state} aria-label="Guardrails" title={notes.join(" · ") || undefined}>
      <strong>{TITLES[guard.state]}</strong>
      <span className="lbl">Trades <b>{`${guard.trades_today} of ${guard.max_trades}`}</b></span>
      <span className="lbl">
        Loss limit <b>{`${formatMoney(guard.loss_used_usd)} of ${formatMoney(guard.loss_limit_usd)}`}</b>
      </span>
      {notes.map((n) => <span key={n} className="guard-note">{n}</span>)}
    </section>
  );
}
