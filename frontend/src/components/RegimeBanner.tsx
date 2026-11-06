import type { Regime } from "../api/types";
import { formatPct } from "../lib/format";

const MARK = { "Trend up": "▲", "Trend down": "▼", Choppy: "◆" } as const;
const TONE = { "Trend up": "up", "Trend down": "down", Choppy: "muted" } as const;

export function RegimeBanner({ regime }: { regime: Regime | null }) {
  return (
    <section className="card regime" aria-label="Market read">
      {!regime ? (
        <span className="muted">The market read is not ready yet. It appears after the first refresh.</span>
      ) : (
        <>
          <strong className={TONE[regime.label]}>
            <span aria-hidden="true">{MARK[regime.label]} </span>
            {regime.label}
          </strong>
          {regime.reasons.map((r) => (
            <span key={r} className="lbl">{r}</span>
          ))}
          {regime.vix && (
            <span className="lbl">
              VIX {regime.vix}
              {regime.vix_change ? ` (${formatPct(regime.vix_change, { signed: true })})` : ""}
            </span>
          )}
          {regime.sectors_up != null && <span className="lbl">{regime.sectors_up} of 11 sectors up</span>}
          {regime.leaders.length > 0 && <span className="lbl">Leaders: {regime.leaders.join(", ")}</span>}
          {regime.partial && <span className="lbl warn">Some inputs are missing</span>}
        </>
      )}
    </section>
  );
}
