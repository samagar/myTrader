import type { MarketRow } from "../api/types";

export interface Trend { tone: "up" | "down" | "flat"; text: string }

/** One plain-English line on how the market is doing, from the index ETFs' change today. */
export function marketTrend(rows: MarketRow[]): Trend | null {
  const pct = (s: string) => {
    const r = rows.find((x) => x.symbol === s);
    return r && r.change_pct !== null ? Number(r.change_pct) : null;
  };
  const core = ["SPY", "QQQ", "DIA"].map(pct).filter((v): v is number => v !== null);
  if (core.length === 0) return null;
  const avg = core.reduce((a, b) => a + b, 0) / core.length;
  const head: [Trend["tone"], string] =
    avg >= 0.75 ? ["up", "Strong rally"]
    : avg >= 0.25 ? ["up", "Steady gains"]
    : avg > -0.25 ? ["flat", "Flat, choppy"]
    : avg > -0.75 ? ["down", "Mild selling"]
    : ["down", "Sharp sell-off"];
  const notes: string[] = [];
  const qqq = pct("QQQ"), dia = pct("DIA"), spy = pct("SPY"), iwm = pct("IWM"), vix = pct("VIXY");
  if (qqq !== null && dia !== null && Math.abs(qqq - dia) >= 0.3) notes.push(qqq > dia ? "tech leading" : "tech lagging");
  if (iwm !== null && spy !== null && Math.abs(iwm - spy) >= 0.3) notes.push(iwm > spy ? "small caps leading" : "small caps lagging");
  if (vix !== null && Math.abs(vix) >= 3) notes.push(vix > 0 ? "fear rising" : "fear easing");
  return { tone: head[0], text: notes.length ? `${head[1]} · ${notes.join(", ")}` : head[1] };
}
