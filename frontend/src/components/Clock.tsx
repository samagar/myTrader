import { useEffect, useState } from "react";

/** Time, date and whether the market is open. Ticks every 15 seconds. Your local time leads; New York, the
 *  market's clock, follows when it differs. */
export function Clock({ marketOpen }: { marketOpen?: boolean }) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 15_000);
    return () => clearInterval(t);
  }, []);
  const hm = { hour: "numeric", minute: "2-digit" } as const;
  const time = now.toLocaleTimeString(undefined, hm);
  const date = now.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
  const ny = now.toLocaleTimeString("en-US", { ...hm, timeZone: "America/New_York" });
  const sameZone = ny === now.toLocaleTimeString("en-US", hm);
  const state = marketOpen === undefined ? "unknown" : marketOpen ? "open" : "closed";
  const word = state === "open" ? "Market open" : state === "closed" ? "Market closed" : "Market —";
  return (
    <div className="clock" role="group" aria-label="Date, time and market status" title="Your local time. New York is the market's clock.">
      <span className={`clock-state ${state}`}><i aria-hidden="true" />{word}</span>
      <span className="clock-time">
        <b className="num">{time}</b>
        <span>{date}{!sameZone && <> · NY {ny}</>}</span>
      </span>
    </div>
  );
}
