import { usePoll } from "../api/client";
import type { RulesView } from "../api/types";

/** The rules Autopilot trades by right now. A value that differs from the default is highlighted. */
export function RulesInForce() {
  const view = usePoll<RulesView>("/api/autopilot/rules", 60_000);
  if (!view) return null;
  return (
    <section className="pm-block" aria-label="Rules list">
      <ul className="plain pm-rulelist">
        {view.rules.map((r) => (
          <li key={r.key}><span>{r.label}</span> <b className={r.changed ? "up" : ""} title={r.changed ? `Default: ${r.default}` : undefined}>{r.value}</b></li>
        ))}
      </ul>
    </section>
  );
}

/** The same list in a modal, opened from the button beside Post-mortem. */
export function RulesModal({ onClose }: { onClose: () => void }) {
  return (
    <div className="modal-back" role="presentation" onClick={onClose}>
      <section className="modal narrow pm" role="dialog" aria-modal="true" aria-label="Rules in force" onClick={(e) => e.stopPropagation()}>
        <div className="row top">
          <h2 className="signal-title">Rules in force</h2>
          <button type="button" className="icon-btn" onClick={onClose}>Close</button>
        </div>
        <RulesInForce />
      </section>
    </div>
  );
}
