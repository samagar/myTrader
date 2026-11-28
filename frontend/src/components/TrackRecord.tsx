import { useLoad } from "../api/client";
import type { RecordView, SetupStats } from "../api/types";

function setupName(setup: string): string {
  const words = setup.replace(/_/g, " ");
  const named = words.replace(/^orb\b/, "Opening range breakout").replace(/^vwap/, "VWAP").replace(/ (long|short)$/, "");
  return named.charAt(0).toUpperCase() + named.slice(1);
}

const pct = (v: string) => `${Math.round(Number(v) * 100)}%`;
const r = (v: string) => `${Number(v) >= 0 ? "+" : "−"}${Math.abs(Number(v)).toFixed(2)}R`;

function line(s: SetupStats): string {
  return s.trades === 0 ? "No results yet" : `${pct(s.win_rate)} win · ${r(s.expectancy_r)} · ${s.trades} trades`;
}

export function TrackRecord() {
  const [loaded] = useLoad<RecordView>("/api/record");
  return (
    <section className="card" aria-labelledby="record-h">
      <h2 className="h" id="record-h">Track record</h2>
      {loaded.state === "error" && <p className="lbl">Couldn't load the record.</p>}
      {loaded.state === "ready" && (
        <>
          <div className="row"><span className="lbl">Engine</span><span>{line(loaded.data.engine)}</span></div>
          <div className="row"><span className="lbl">You</span><span>{line(loaded.data.you)}</span></div>
          <h3>Setups</h3>
          <ul className="plain">
            {Object.entries(loaded.data.setups).map(([name, s]) => (
              <li key={name} className="setup-row">
                <span>{setupName(name)} {name.endsWith("short") ? "(short)" : "(long)"}</span>
                <span className={s.live || s.practice ? "up" : "lbl"}>
                  {loaded.data.paused.includes(name) ? "Paused" : s.live ? "Live" : s.practice ? "Practice" : s.backtest ? "No edge" : "Not tested"}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
