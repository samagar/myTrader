import type { DayResult } from "../api/types";
import { formatPct, isNegative, magnitude } from "../lib/format";
import { formatDay } from "../lib/time";

type Kind = "unknown" | "estimate" | "up" | "down" | "flat";

function kindOf(d: DayResult): Kind {
  if (d.pct == null) return "unknown";
  if (!d.complete) return "estimate";
  return Number(d.pct) === 0 ? "flat" : isNegative(d.pct) ? "down" : "up";
}

function strength(pct: string | null): 1 | 2 {
  return (magnitude(pct) ?? 0) >= 2 ? 2 : 1;
}

function describe(d: DayResult, kind: Kind): string {
  const day = formatDay(d.day);
  if (kind === "unknown") return `${day}, unknown`;
  const pct = formatPct(d.pct, { signed: true });
  return kind === "estimate" ? `${day}, ${pct}, estimate` : `${day}, ${pct}`;
}

export function DayHeatmap({ days }: { days: DayResult[] }) {
  const shown = days.slice(-20);
  const known = shown.filter((d) => d.pct != null && d.complete);
  const green = known.filter((d) => kindOf(d) === "up").length;
  return (
    <>
      {shown.length === 0 ? (
        <p className="muted">No finished trading days this month yet.</p>
      ) : (
        <ul className="heatmap" aria-label="Daily P&L percent, this month">
          {shown.map((d) => {
            const kind = kindOf(d);
            return (
              <li
                key={d.day}
                className="hm-cell"
                data-kind={kind}
                data-strength={kind === "up" || kind === "down" ? strength(d.pct) : undefined}
                aria-label={describe(d, kind)}
                title={describe(d, kind)}
              >
                {kind === "unknown" ? "—" : `${kind === "estimate" ? "~" : ""}${formatPct(d.pct, { signed: true })}`}
              </li>
            );
          })}
        </ul>
      )}
      <div className="row hm-foot">
        <span className="lbl">
          Green days {green} of {known.length}
        </span>
        <span className="lbl">~ estimate · — unknown</span>
      </div>
    </>
  );
}
