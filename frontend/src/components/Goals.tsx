import type { LiveState } from "../api/types";
import { formatMoney } from "../lib/format";
import { GoalCard } from "./GoalCard";

export function Goals({ live }: { live: LiveState }) {
  const g = live.goals;
  if (!g) {
    return (
      <section className="card" aria-labelledby="goals-h">
        <h2 className="h" id="goals-h">Goals</h2>
        <p className="muted">Goals appear after the first sync.</p>
      </section>
    );
  }
  const used = formatMoney(g.loss_limit_used_usd, { cents: true });
  const limit = formatMoney(g.loss_limit_usd, { cents: true });
  // Only on a known, complete number in a live session. An estimate shows the plain line instead.
  const lossHit = g.alerts_allowed && g.loss_limit_hit;
  const goalHit = g.alerts_allowed && g.goal_hit;
  return (
    <section className="card goals" aria-labelledby="goals-h">
      <h2 className="h" id="goals-h">Goals</h2>
      <GoalCard goal={g.today} unknownReason="Today's P&L is not known yet." />
      <GoalCard goal={g.week} unknownReason="No finished days to count yet." />
      <GoalCard goal={g.month} unknownReason="No finished days to count yet." />
      <div className="callout" role="status">
        {lossHit ? (
          <strong className="down">Loss limit reached ({used} of {limit})</strong>
        ) : goalHit ? (
          <strong className="up">Goal hit, lock it in</strong>
        ) : (
          <span>Loss limit: {used} of {limit} used.</span>
        )}
        {lossHit && goalHit && <div><strong className="up">Goal hit, lock it in</strong></div>}
      </div>
    </section>
  );
}
