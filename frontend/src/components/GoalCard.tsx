import type { GoalProgress, Pace } from "../api/types";
import { formatMoney, formatPct, signOf } from "../lib/format";
import { EstimateTag, plural } from "./bits";

const TITLE: Record<string, string> = { today: "Today", week: "This week", month: "This month" };
const PACE: Record<Pace, string> = { ahead: "Ahead of pace", on_track: "On pace", behind: "Behind pace" };

function barWidth(progress: string | null): number {
  const n = progress == null ? NaN : Number(progress);
  return Number.isFinite(n) ? Math.max(0, Math.min(1, n)) * 100 : 0;
}

/** `unknownReason` is the copy for a goal whose figure is not known at all. */
export function GoalCard({ goal, unknownReason }: { goal: GoalProgress; unknownReason: string }) {
  const title = TITLE[goal.name] ?? goal.name;
  const unknown = goal.actual_usd == null && goal.actual_pct == null;
  const reasons: string[] = [];
  if (!unknown && goal.missing_days > 0) reasons.push(`Missing ${plural(goal.missing_days, "day", "days")}`);
  if (!unknown && goal.has_estimates) reasons.push("Includes estimated days");
  const sign = signOf(goal.actual_pct);
  const width = barWidth(goal.progress);
  return (
    <div className="goal" role="group" aria-label={`${title} goal`}>
      <div className="row">
        <span className="goal-name">{title}</span>
        <span className="goal-pace">{goal.pace ? PACE[goal.pace] : DASH_PACE}</span>
      </div>
      <div className="row goal-figures">
        <span className={`num goal-now ${sign === 1 ? "up" : sign === -1 ? "down" : ""}`}>
          {formatPct(goal.actual_pct, { signed: true })}
        </span>
        <span className="lbl">of {formatPct(goal.target_pct)}</span>
      </div>
      <div className="lbl">
        {unknown
          ? unknownReason
          : `${formatMoney(goal.actual_usd, { signed: true })} of ${formatMoney(goal.target_usd)}`}
      </div>
      <div
        className="bar"
        role="progressbar"
        aria-label={`${title} goal progress`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={unknown ? undefined : Math.round(width)}
        aria-valuetext={unknown ? "Unknown" : `${Math.round(width)}% of target`}
      >
        <i style={{ width: `${width}%` }} />
      </div>
      {reasons.length > 0 && <EstimateTag reasons={reasons} />}
    </div>
  );
}

const DASH_PACE = "—";
