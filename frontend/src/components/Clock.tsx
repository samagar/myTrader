import { useEffect, useState } from "react";

/** Date and time, ticking every 15 seconds: your local time, with New York market time when it differs. */
export function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 15_000);
    return () => clearInterval(t);
  }, []);
  const day = now.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", year: "numeric" });
  const time = now.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const ny = now.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "America/New_York" });
  const sameZone = ny === now.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return (
    <div className="clock" aria-label="Date and time" title="Your local time; New York is the market's clock">
      <span>{day}</span>
      <b className="num">{time}</b>
      {!sameZone && <span className="lbl">NY {ny}</span>}
    </div>
  );
}
