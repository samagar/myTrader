import type { MarketRow } from "../api/types";

export interface Trend { tone: "up" | "down" | "flat"; text: string; avg: number }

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
    avg >= 0.75 ? ["up", "Stocks are rallying strongly"]
    : avg >= 0.25 ? ["up", "Stocks are drifting higher"]
    : avg > -0.25 ? ["flat", "Stocks are flat and choppy"]
    : avg > -0.75 ? ["down", "Stocks are under mild selling pressure"]
    : ["down", "Stocks are sharply lower"];
  const qqq = pct("QQQ"), dia = pct("DIA"), spy = pct("SPY"), iwm = pct("IWM"), vix = pct("VIXY");
  const move = (v: number) => (Math.abs(v) < 0.05 ? "flat" : `${v > 0 ? "up" : "down"} ${Math.abs(v).toFixed(2)}%`);
  const figures = [spy !== null ? `the S&P 500 ${move(spy)}` : "", qqq !== null ? `the Nasdaq ${move(qqq)}` : ""].filter(Boolean).join(" and ");
  const first = `${head[1]}${figures ? `, with ${figures}` : ""}.`;
  const clauses: string[] = [];
  if (qqq !== null && dia !== null && Math.abs(qqq - dia) >= 0.3) clauses.push(`tech is ${qqq > dia ? "leading" : "lagging"} the Dow`);
  if (iwm !== null && spy !== null && Math.abs(iwm - spy) >= 0.3) clauses.push(`small caps are ${iwm > spy ? "leading" : "lagging"}`);
  if (vix !== null && Math.abs(vix) >= 3) clauses.push(`fear is ${vix > 0 ? "rising" : "easing"}`);
  const joined = clauses.length > 1 ? `${clauses.slice(0, -1).join(", ")} and ${clauses[clauses.length - 1]}` : clauses[0];
  const second = joined ? `${joined[0].toUpperCase()}${joined.slice(1)}.` : head[0] === "flat" ? "No clear direction yet." : "";
  return { tone: head[0], text: second ? `${first} ${second}` : first, avg };
}
