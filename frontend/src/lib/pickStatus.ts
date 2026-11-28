export type PickStatus = "fresh" | "moved" | "stopped" | "target";

export const PICK_WORDS: Record<Exclude<PickStatus, "fresh">, string> = { moved: "Moved", stopped: "Stopped out", target: "Target hit" };

/** Where the live price is against a pick's planned levels (which come from the last close).
 *  Moved means the price is more than half the stop distance away from the planned entry. */
export function pickStatus(side: "buy" | "short", plan: { entry: string | number; stop: string | number; target: string | number } | null | undefined, price: string | number | null | undefined): PickStatus | null {
  if (!plan || price === null || price === undefined) return null;
  const [entry, stop, target, now] = [Number(plan.entry), Number(plan.stop), Number(plan.target), Number(price)];
  if ([entry, stop, target, now].some((n) => !Number.isFinite(n))) return null;
  const sign = side === "buy" ? 1 : -1;
  if ((now - stop) * sign <= 0) return "stopped";
  if ((now - target) * sign >= 0) return "target";
  return Math.abs(now - entry) > Math.abs(entry - stop) / 2 ? "moved" : "fresh";
}
