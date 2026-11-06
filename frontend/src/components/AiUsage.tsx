import type { Loaded } from "../api/client";
import type { AiUsageView } from "../api/types";
import { formatMoney, formatPct } from "../lib/format";

const cents = (v: string | null) => formatMoney(v, { cents: true });

export function AiUsage({ usage }: { usage: Loaded<AiUsageView> }) {
  if (usage.state === "loading") return <p className="muted">Loading AI usage.</p>;
  if (usage.state === "error") {
    return (
      <p className="muted">{"Couldn't read AI usage. The budget is unknown, so AI spend shows as —."}</p>
    );
  }
  const u = usage.data;
  const pct = Math.max(0, Math.min(100, Number(u.budget_used_pct) || 0));
  const features = Object.entries(u.by_feature);
  const empty = features.length === 0 && Number(u.month) === 0;
  return (
    <div className="ai" data-state={u.can_spend}>
      <div className="row">
        <span className="num ai-spend">{cents(u.month)}</span>
        <span className="lbl">of {cents(u.budget_usd)} this month</span>
      </div>
      <div
        className="bar"
        role="progressbar"
        aria-label="AI budget used"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(pct)}
        aria-valuetext={`${formatPct(u.budget_used_pct)} of the monthly budget`}
      >
        <i style={{ width: `${pct}%` }} />
      </div>
      {u.can_spend === "warn" && (
        <p className="note"><strong>Nearing the monthly budget.</strong> {formatPct(u.budget_used_pct)} is used.</p>
      )}
      {u.can_spend === "paused" && (
        <p className="note bad"><strong>AI calls are paused.</strong> The monthly budget is used up, so they resume next month or when you raise it.</p>
      )}
      {empty ? (
        <p className="muted">No AI calls yet. Nothing is spent until an AI feature is turned on.</p>
      ) : (
        <>
          <div className="lbl">Today {cents(u.today)} · This week {cents(u.week)}</div>
          <ul className="plain">
            {features.map(([name, cost]) => (
              <li key={name} className="row"><span>{name}</span><span className="num">{cents(cost)}</span></li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
