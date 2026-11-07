import { useState } from "react";
import type { LiveState, Signal } from "../api/types";
import { GuardBar } from "../components/GuardBar";
import { InPlay } from "../components/InPlay";
import { SignalDetail } from "../components/SignalDetail";
import { SignalList } from "../components/SignalList";
import { TrackRecord } from "../components/TrackRecord";

const FILTERS = ["All", "Intraday", "Swing", "Long", "Short"] as const;
type Filter = (typeof FILTERS)[number];

function matches(s: Signal, f: Filter): boolean {
  if (f === "All") return true;
  return f === "Intraday" || f === "Swing" ? s.style === f.toLowerCase() : s.side === f.toLowerCase();
}

/** Best first, with open signals ahead of ended ones. */
function ranked(signals: Signal[]): Signal[] {
  return [...signals].sort((a, b) => Number(b.state === "open") - Number(a.state === "open") || b.score - a.score);
}

export function Trade({ live }: { live: LiveState }) {
  const [filter, setFilter] = useState<Filter>("All");
  const [picked, setPicked] = useState<number | null>(null);
  const shown = ranked((live.signals ?? []).filter((s) => matches(s, filter)));
  const selected = shown.find((s) => s.id === picked) ?? shown[0] ?? null;
  return (
    <main className="page" id="main">
      <h1>Trade</h1>
      <div className="stack">
        <GuardBar guard={live.guard} />
        <div className="filters" role="group" aria-label="Filter signals">
          {FILTERS.map((f) => (
            <button key={f} type="button" className="chip-button" aria-pressed={f === filter} onClick={() => setFilter(f)}>{f}</button>
          ))}
        </div>
        <div className="trade-grid">
          <div className="stack">
            <SignalList signals={shown} selected={selected?.id ?? null} onSelect={setPicked} />
            {shown.length === 0 && (
              <p className="card lbl">No signals yet. One unproven rule runs in Practice: opening range longs on stocks that gapped 3% or more, scoring 80 or above. Expect about two a week. Other setups stay off until they pass testing.</p>
            )}
          </div>
          {selected ? <SignalDetail key={selected.id} signal={selected} /> : <div />}
          <div className="stack">
            <InPlay rows={live.in_play} />
            <TrackRecord />
          </div>
        </div>
      </div>
    </main>
  );
}
