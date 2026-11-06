import type { SourceState, StatusView } from "../api/types";
import { formatEt } from "../lib/time";
import { ReconnectSteps, robinhoodIssue } from "./bits";

const NAME: Record<string, string> = { alpaca: "Alpaca", yahoo: "Yahoo", robinhood: "Robinhood" };
const STATE: Record<SourceState, string> = { live: "Live", down: "Down", reauth: "Needs reconnecting" };
const TONE: Record<SourceState, string> = { live: "ok", down: "warn", reauth: "bad" };
const STREAM = { running: "Running", stopped: "Stopped", failed: "Failed" } as const;

export function SourceStatus({ status }: { status: StatusView | null }) {
  if (!status) return <p className="muted">Waiting for the first status from the app.</p>;
  const entries = Object.entries(status.sources);
  const issue = robinhoodIssue(status);
  return (
    <div>
      {entries.length === 0 ? (
        <p className="muted">No sources have reported yet.</p>
      ) : (
        <ul className="plain sources" aria-label="Data sources">
          {entries.map(([key, src]) => {
            const when = formatEt(src.last_ok);
            const note =
              src.state === "live"
                ? when ? `Updated ${when}` : "Connected"
                : when ? `Last synced ${when}` : "Not synced yet";
            return (
              <li key={key} className="source">
                <span className="dot" data-tone={TONE[src.state]} aria-hidden="true" />
                <strong>{NAME[key] ?? key}</strong>
                <span>{STATE[src.state]}</span>
                <span className="muted">{note}</span>
                {src.detail && <span className="muted">{src.detail}</span>}
              </li>
            );
          })}
        </ul>
      )}
      <p className="lbl">
        Price stream: {STREAM[status.stream.state] ?? status.stream.state}
        {status.stream.detail ? `. ${status.stream.detail}` : ""} · Market {status.market_open ? "open" : "closed"}
      </p>
      {issue === "reauth" && (
        <div className="callout">
          <h3>Reconnect Robinhood</h3>
          <ReconnectSteps command={status.reconnect_command} />
        </div>
      )}
    </div>
  );
}
