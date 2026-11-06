import type { LiveState } from "../api/types";
import { HoldingsTable } from "../components/HoldingsTable";
import {
  EstimateTag, MarketNote, ReconnectSteps, SyncNote, dayWords, plural, pnlEstimateReasons, robinhoodIssue, sentence,
} from "../components/bits";
import { DASH, formatMoney, formatPct, isNegative, minusWhole, signOf } from "../lib/format";

const PDT_LINE = 25000;

function Stat({ label, value, tone, note, id }: { label: string; value: string; tone?: string; note?: string; id: string }) {
  return (
    <div className="card stat" data-testid={id}>
      <span className="lbl">{label}</span>
      <b className={`num ${tone ?? ""}`}>{value}</b>
      {note && <span className="lbl">{note}</span>}
    </div>
  );
}

const toneOf = (v: string | null | undefined) => (signOf(v) === 1 ? "up" : signOf(v) === -1 ? "down" : "");

export function Portfolio({ live }: { live: LiveState }) {
  const p = live.portfolio;
  const status = live.status;
  const positions = p?.positions ?? [];
  const distance = minusWhole(p?.equity, PDT_LINE);
  const shorts = positions.filter((x) => isNegative(x.qty)).length;
  const reasons = p ? pnlEstimateReasons(p) : [];
  const issue = robinhoodIssue(status);
  const day = dayWords(p?.trading_day);
  return (
    <main className="page" id="main">
      <h1>Portfolio</h1>
      <div className="stack">
        <SyncNote status={status} syncedAt={p?.synced_at ?? null} />
        <MarketNote status={status} />
        {issue === "reauth" && status && (
          <section className="card" aria-labelledby="reauth-h">
            <h2 className="h" id="reauth-h">Reconnect Robinhood</h2>
            <p className="muted">The session has expired, so account numbers are paused.</p>
            <ReconnectSteps command={status.reconnect_command} />
          </section>
        )}
        <section className="stats" aria-label="Account summary">
          <Stat id="stat-equity" label="Equity" value={formatMoney(p?.equity)} note={p?.equity == null ? "Waiting for the first sync" : undefined} />
          <Stat
            id="stat-today"
            label={sentence(day)}
            value={formatMoney(p?.day_pnl, { signed: true, cents: true })}
            tone={toneOf(p?.day_pnl)}
            note={p?.day_pnl != null ? formatPct(p.day_pnl_pct, { signed: true }) : "Not enough data yet"}
          />
          <Stat id="stat-bp" label="Buying power" value={formatMoney(p?.buying_power)} />
          <Stat
            id="stat-pdt"
            label="Above $25k PDT line"
            value={formatMoney(distance, { signed: true })}
            tone={toneOf(distance)}
            note={distance == null ? "Needs equity" : isNegative(distance) ? "Below the line" : undefined}
          />
          <Stat
            id="stat-realized"
            label={`Closed trades ${day}`}
            value={p?.realized_failed ? DASH : formatMoney(p?.realized_today, { signed: true, cents: true })}
            tone={p?.realized_failed ? undefined : toneOf(p?.realized_today)}
            note="The day's move on closed trades, not Robinhood's realized figure"
          />
        </section>
        {p?.realized_failed && <p className="note">{"Realized P&L couldn't be read, so the day's total may be off."}</p>}
        {reasons.length > 0 && p?.day_pnl != null && <EstimateTag reasons={reasons} />}
        {p?.baseline_approximate && (
          <p className="note">Numbers since the last close may cover more than one day.</p>
        )}
        {live.goals?.pdt_warning && (
          <p className="note bad" role="alert">
            <strong>Pattern day trader warning.</strong> Equity is close to the $25,000 day-trading line. Check the rules before day trading.
          </p>
        )}
        <section className="card" aria-labelledby="hold-h">
          <div className="row">
            <h2 className="h" id="hold-h">Holdings</h2>
            <span className="lbl">
              {plural(positions.length, "position", "positions")}
              {shorts > 0 ? ` · ${shorts} short` : ""}
            </span>
          </div>
          {positions.length === 0 ? (
            <div className="invite">
              <h3>Connect Robinhood</h3>
              <p className="muted">
                {issue === "reauth"
                  ? "Holdings appear here after you reconnect above."
                  : p?.equity != null && issue === null
                    ? "No open positions came back. If that looks wrong, sign in again."
                    : "Sign in to see your holdings here."}
              </p>
              {issue !== "reauth" && status && <ReconnectSteps command={status.reconnect_command} />}
            </div>
          ) : (
            <HoldingsTable positions={positions} />
          )}
        </section>
      </div>
    </main>
  );
}
