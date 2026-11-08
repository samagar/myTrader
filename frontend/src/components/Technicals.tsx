import type { Reading } from "../api/types";

/** The evidence behind a call: each indicator, what it reads, and which way it leans. */
export function Technicals({ readings }: { readings: Reading[] }) {
  return (
    <div className="readings" role="table" aria-label="Technical analysis">
      {readings.map((r) => (
        <div key={r.name} className="reading" data-stance={r.stance} role="row">
          <span className="dot" aria-hidden="true" />
          <span className="rname"><b>{r.name}</b><span className="num">{r.value}</span></span>
          <span className="lbl">{r.note} <span className="sr-only">({r.stance === "bull" ? "bullish" : r.stance === "bear" ? "bearish" : "neutral"})</span></span>
        </div>
      ))}
    </div>
  );
}
