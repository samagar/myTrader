import { usePoll } from "../api/client";
import type { RulesView } from "../api/types";

/** The rules Autopilot trades by right now. A value that differs from the default is highlighted. */
export function RulesInForce() {
  const view = usePoll<RulesView>("/api/autopilot/rules", 60_000);
  if (!view) return null;
  return (
    <section className="pm-block" aria-label="Rules in force">
      <h3>Rules in force</h3>
      <ul className="plain pm-rulelist">
        {view.rules.map((r) => (
          <li key={r.key}><span>{r.label}</span> <b className={r.changed ? "up" : ""} title={r.changed ? `Default: ${r.default}` : undefined}>{r.value}</b></li>
        ))}
      </ul>
    </section>
  );
}
