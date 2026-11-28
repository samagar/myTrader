import type { PaperRow } from "../api/types";

export const END_LABEL = { open: "Open", target: "Hit target", stop: "Stopped out", timeout: "Timed out", manual: "Closed early", override: "Sold by you" } as const;

export interface Review { headline: string; learned: string; next: string[] }

/** What a closed practice trade teaches, in plain words. Based on how it ended and its R result. */
export function reviewTrade(t: PaperRow): Review {
  const r = Number(t.r_multiple ?? 0);
  const extra = r <= -1.2
    ? " It lost more than the 1R you planned, which usually means a gap or a slow fill past the stop. Check how big the stock's overnight or opening moves are."
    : r >= 2 ? " A result of 2R or more is what the plan is built to produce, so note what made this one clean." : "";
  switch (t.state) {
    case "target":
      return {
        headline: "It reached the target.",
        learned: `The plan worked: entry, stop and target were set before the trade and price respected them.${extra}`,
        next: ["Keep the same entry rules for this kind of idea.", "Write down what made it a good one, such as volume, news, or a clear trend.", "Do not widen risk to make the next one bigger. Size with the 0.5% rule."],
      };
    case "stop":
      return {
        headline: "The stop was hit.",
        learned: `A planned small loss is part of the system. The stop did its job and capped the damage.${extra}`,
        next: ["Did you enter after a big run, chasing the move?", "Was the wider market falling while you were long, or rising while you were short?", "If the same kind of idea keeps stopping out, pause it and check the Practice scorecard."],
      };
    case "timeout":
      return {
        headline: "Neither the stop nor the target was reached.",
        learned: `The idea did not move enough in time. That usually means low interest in the stock.${extra}`,
        next: ["Favor ideas with higher relative volume or a clear news catalyst.", "Skip stocks whose typical move is smaller than your target."],
      };
    case "manual":
      return {
        headline: "You closed this one by hand.",
        learned: `The R result shows what that choice earned compared with the plan.${extra}`,
        next: ["Compare with what the stop or target would have done. Did closing early help or cost you?", "If you keep overriding the plan, ask what you saw that the plan did not."],
      };
    default:
      return { headline: "Still open.", learned: "Nothing to learn until it closes.", next: [] };
  }
}

export const rLabel = (v: string | null) => (v === null ? "—" : `${Number(v) >= 0 ? "+" : "−"}${Math.abs(Number(v)).toFixed(2)}R`);
