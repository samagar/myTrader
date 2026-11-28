import { useState } from "react";
import { getJson } from "../api/client";
import type { IndicativePlan, LiveCheckView } from "../api/types";

const NAMES: Record<string, string> = {
  orb_long: "Opening range breakout (long)", orb_short: "Opening range breakdown (short)",
  vwap_reclaim_long: "VWAP reclaim (long)", vwap_loss_short: "VWAP loss (short)",
};
const STATUS = { firing: "Firing now", fired_earlier: "Fired earlier", not_met: "Not met" } as const;
const money = (v: string | null | undefined) => (v == null ? "—" : `$${Number(v).toFixed(2)}`);

/** Suggested levels from the last close. Starting points to confirm against the live price. */
export function PlanTiles({ plan, side }: { plan: IndicativePlan; side: "buy" | "short" }) {
  const sessions = plan.hold.includes("same day") ? "Same day" : "2–5 sessions";
  const sub = plan.hold.includes("same day") ? "out by the close" : "about 2 to 5 trading days";
  return (
    <div>
      <div className="plan levels" role="group" aria-label={`Levels to ${side === "buy" ? "buy" : "short"}`}>
        <div className="tile"><span className="lbl">Entry</span><b>{money(plan.entry)}</b><span className="lbl">{side === "buy" ? "buy near" : "short near"}</span></div>
        <div className="tile"><span className="lbl">Stop</span><b className="down">{money(plan.stop)}</b><span className="lbl">risk {plan.risk_pct}%</span></div>
        <div className="tile"><span className="lbl">Target</span><b className="up">{money(plan.target)}</b><span className="lbl">{Number(plan.reward_risk)}:1 reward</span></div>
        <div className="tile"><span className="lbl">Hold</span><b>{sessions}</b><span className="lbl">{sub}</span></div>
      </div>
      <p className="lbl note">From yesterday's close. Re-check against the live price.</p>
    </div>
  );
}

export interface Check {
  view: LiveCheckView | null;
  busy: boolean;
  error: string | null;
  run: () => void;
}

/** Asks the live engine how a ticker stands against the day-trade rules right now. */
export function useLiveCheck(symbol: string): Check {
  const [view, setView] = useState<LiveCheckView | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      setView(await getJson<LiveCheckView>(`/api/symbol/${encodeURIComponent(symbol)}/live`));
    } catch {
      setError("Couldn't run the live check. Try again.");
    } finally {
      setBusy(false);
    }
  };
  return { view, busy, error, run };
}

export function LiveCheckButton({ check }: { check: Check }) {
  return <button type="button" className="icon-btn" onClick={check.run} disabled={check.busy}>{check.busy ? "Checking…" : check.view ? "Check again" : "Run live check"}</button>;
}

/** The analysis itself, shown once a check has run. */
export function LiveCheckResult({ symbol, check }: { symbol: string; check: Check }) {
  const { view, error } = check;
  if (!view && !error) return null;
  return (
    <section className="live-check" aria-label={`${symbol} Trade now check`}>
      <h3 className="h">Trade now check</h3>
      {error && <p className="down note" role="alert">{error}</p>}
      {view && view.state !== "ok" && <p className="lbl">{view.message}</p>}
      {view && view.state === "ok" && (
        <div className="stack tight">
          <p className="callout"><b>{view.verdict}</b></p>
          <div className="plan">
            <div className="tile"><span className="lbl">Price</span><b>{money(view.price)}</b></div>
            <div className="tile"><span className="lbl">VWAP</span><b>{money(view.vwap)}</b></div>
            <div className="tile"><span className="lbl">Relative volume</span><b>{view.rvol == null ? "—" : `${Number(view.rvol).toFixed(1)}x`}</b></div>
            <div className="tile"><span className="lbl">Gap at open</span><b>{view.gap_pct == null ? "—" : `${Number(view.gap_pct).toFixed(1)}%`}</b></div>
            <div className="tile"><span className="lbl">Opening range</span><b>{money(view.range_low)}–{money(view.range_high)}</b></div>
          </div>
          <ul className="plain stack tight" aria-label="Day-trade rules">
            {view.rules?.map((r) => (
              <li key={r.setup} className="rule-row">
                <b>{NAMES[r.setup] ?? r.setup}</b>
                <span className={`chip ${r.status}`}>{STATUS[r.status]}</span>
                <span className="lbl">{r.allowed ? "Trade now may use it" : "Not proven: ignored by Trade now"}</span>
                {r.plan && <span className="lbl">Entry {money(r.plan.entry_low)}–{money(r.plan.entry_high)} · Stop {money(r.plan.stop)} · Target {money(r.plan.target)}</span>}
              </li>
            ))}
          </ul>
          <p className="lbl note">{view.caution}</p>
        </div>
      )}
    </section>
  );
}

/** Button and analysis together, for places that show them as one block. */
export function LiveCheck({ symbol }: { symbol: string }) {
  const check = useLiveCheck(symbol);
  return (
    <div className="stack tight">
      <div className="row"><h3 className="h">Trade now check</h3><LiveCheckButton check={check} /></div>
      <LiveCheckResult symbol={symbol} check={check} />
    </div>
  );
}
