import { useEffect, useState, type FormEvent } from "react";
import { ApiError, sendJson, usePoll, useLoad } from "../api/client";
import type { GoalsView, SettingsView } from "../api/types";
import { formatMoney } from "../lib/format";

type Saved = { state: "idle" } | { state: "saving" } | { state: "saved" } | { state: "failed"; messages: string[] };
const NUMBER = /^\d+(\.\d+)?$/;
const WHOLE = /^\d+$/;
const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;

function Num({ label, value, onChange, hint, type = "text", error }: { label: string; value: string; onChange: (v: string) => void; hint?: string; type?: string; error?: string }) {
  return (
    <label className="st-field">
      <span className="lbl tr-cap">{label}</span>
      <input type={type} inputMode={type === "text" ? "decimal" : undefined} aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} aria-invalid={error ? true : undefined} />
      {hint && <span className="lbl">{hint}</span>}
      {error && <span className="problem">{error}</span>}
    </label>
  );
}

async function patch(body: unknown, set: (s: Saved) => void, done: (s: SettingsView) => void) {
  set({ state: "saving" });
  try {
    done(await sendJson<SettingsView>("PATCH", "/api/settings", body));
    set({ state: "saved" });
  } catch (e) {
    set({ state: "failed", messages: e instanceof ApiError && e.messages.length ? e.messages : ["Couldn't save. Try again in a moment."] });
  }
}

function Result({ saved }: { saved: Saved }) {
  return (
    <>
      <span role="status" className="lbl">{saved.state === "saving" ? "Saving…" : saved.state === "saved" ? "Saved." : ""}</span>
      {saved.state === "failed" && <span role="alert" className="problem">{saved.messages.join(" ")}</span>}
    </>
  );
}

function LimitsForm({ s, onSaved, goals }: { s: SettingsView; onSaved: (v: SettingsView) => void; goals: GoalsView | null }) {
  const init = () => ({
    goal: s.goals.daily_usd ?? "", loss: s.risk.daily_loss_limit_usd ?? "", trades: String(s.signals.max_trades_per_day),
    risk: s.signals.risk_per_trade_pct, pdt: s.risk.pdt_warn_equity,
  });
  const [v, setV] = useState(init);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState<Saved>({ state: "idle" });
  useEffect(() => setV(init()), [s]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: keyof ReturnType<typeof init>) => (x: string) => setV((o) => ({ ...o, [k]: x }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const found: Record<string, string> = {};
    if (!NUMBER.test(v.goal.trim()) || Number(v.goal) <= 0) found.goal = "A dollar amount above 0.";
    if (!NUMBER.test(v.loss.trim()) || Number(v.loss) <= 0) found.loss = "A dollar amount above 0.";
    if (!WHOLE.test(v.trades.trim()) || Number(v.trades) < 1) found.trades = "A whole number, 1 or more.";
    if (!NUMBER.test(v.risk.trim()) || Number(v.risk) <= 0) found.risk = "A percent above 0.";
    if (!NUMBER.test(v.pdt.trim())) found.pdt = "A dollar amount, 0 or more.";
    setProblems(found);
    if (Object.keys(found).length) return;
    void patch({
      goals: { daily_usd: v.goal.trim() },
      risk: { daily_loss_limit_usd: v.loss.trim(), pdt_warn_equity: v.pdt.trim() },
      signals: { max_trades_per_day: Number(v.trades), risk_per_trade_pct: v.risk.trim() },
    }, setSaved, onSaved);
  };
  const t = goals?.today;
  return (
    <form className="card st-limits" onSubmit={submit} noValidate aria-label="Limits">
      <h2 className="h">Limits</h2>
      <p className="lbl">One set of limits for you and for the practice accounts. Goals and the loss limit are measured on your Day accounts. Autopilot and Run now trade within these: risk per trade and trades a day are ceilings on the rule book, and they stop new trades once the loss limit or goal is reached.</p>
      {t && (
        <p className="st-today-box" aria-label="Today on your Day accounts">
          Today on your Day accounts: <b className={t.actual_usd !== null && Number(t.actual_usd) < 0 ? "down" : "up"}>{t.actual_usd === null ? "unknown" : formatMoney(t.actual_usd, { signed: true, cents: true })}</b>
          {goals?.loss_limit_usd && <span className="lbl"> · loss used {formatMoney(goals.loss_limit_used_usd ?? "0", { cents: false })} of {formatMoney(goals.loss_limit_usd, { cents: false })}</span>}
          {goals?.goal_hit && <span className="chip firing"> goal reached</span>}{goals?.loss_limit_hit && <span className="chip firing"> loss limit reached</span>}
        </p>
      )}
      <div className="st-form-row">
        <Num label="Daily goal ($)" value={v.goal} onChange={set("goal")} error={problems.goal} />
        <Num label="Daily loss limit ($)" value={v.loss} onChange={set("loss")} error={problems.loss} />
        <Num label="Most trades a day" value={v.trades} onChange={set("trades")} error={problems.trades} />
        <Num label="Risk per trade (%)" value={v.risk} onChange={set("risk")} error={problems.risk} hint="Of the account, at the stop." />
        <Num label="Day-trading warning below equity ($)" value={v.pdt} onChange={set("pdt")} error={problems.pdt} />
      </div>
      <div className="row-gap"><button type="submit" className="btn btn-primary" disabled={saved.state === "saving"}>Save limits</button><Result saved={saved} /></div>
    </form>
  );
}

function AlertsForm({ s, onSaved }: { s: SettingsView; onSaved: (v: SettingsView) => void }) {
  const a = s.alerts;
  const init = () => ({ perHour: String(a.max_per_hour), cooldown: String(a.cooldown_minutes), start: a.quiet_start ?? "", end: a.quiet_end ?? "" });
  const [v, setV] = useState(init);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState<Saved>({ state: "idle" });
  useEffect(() => setV(init()), [s]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: keyof ReturnType<typeof init>) => (x: string) => setV((o) => ({ ...o, [k]: x }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const found: Record<string, string> = {};
    if (!WHOLE.test(v.perHour.trim())) found.perHour = "A whole number, 0 or more.";
    if (!WHOLE.test(v.cooldown.trim())) found.cooldown = "A whole number of minutes, 0 or more.";
    if (v.start && !HHMM.test(v.start)) found.start = "Use hours and minutes, like 22:00.";
    if (v.end && !HHMM.test(v.end)) found.end = "Use hours and minutes, like 07:00.";
    if (!!v.start !== !!v.end) found.quiet = "Set both quiet hours, or leave both empty.";
    setProblems(found);
    if (Object.keys(found).length) return;
    void patch({ alerts: { max_per_hour: Number(v.perHour), cooldown_minutes: Number(v.cooldown), quiet_start: v.start || null, quiet_end: v.end || null } }, setSaved, onSaved);
  };
  return (
    <form className="card st-limits" onSubmit={submit} noValidate aria-label="Alerts">
      <h2 className="h">Alerts</h2>
      <p className="lbl">Goal reached, loss limit reached, near the day-trading line, and Robinhood needing a sign-in reach you as a desktop and phone notification. A sign-in alert ignores the cap and quiet hours.</p>
      <div className="st-form-row">
        <Num label="Alerts per hour (most)" value={v.perHour} onChange={set("perHour")} error={problems.perHour} />
        <Num label="Cooldown between repeats (minutes)" value={v.cooldown} onChange={set("cooldown")} error={problems.cooldown} />
        <Num label="Quiet hours start" type="time" value={v.start} onChange={set("start")} error={problems.start} hint="New York time." />
        <Num label="Quiet hours end" type="time" value={v.end} onChange={set("end")} error={problems.end} hint="Can cross midnight." />
      </div>
      {problems.quiet && <p className="problem" role="alert">{problems.quiet}</p>}
      <div className="row-gap"><button type="submit" className="btn btn-primary" disabled={saved.state === "saving"}>Save alerts</button><Result saved={saved} /></div>
    </form>
  );
}

function PaperMode({ s, onSaved }: { s: SettingsView; onSaved: (v: SettingsView) => void }) {
  const paper = s.signals.paper_mode;
  const toggle = async () => {
    if (paper && !window.confirm("Switch to real signals? Results will count as real trades. Only do this after comparing live results with the backtests.")) return;
    onSaved(await sendJson<SettingsView>("PATCH", "/api/settings", { signals: { paper_mode: !paper } }));
  };
  return (
    <section className="card st-limits" aria-label="Paper mode">
      <h2 className="h">Paper mode</h2>
      <p className="lbl">{paper ? "On: signals are labelled Practice while you compare them with the backtests." : "Off: new signals count as real."}</p>
      <div className="row-gap"><button type="button" className="btn btn-sm" onClick={toggle}>{paper ? "Switch to real signals" : "Back to paper mode"}</button></div>
    </section>
  );
}

/** Limits, alerts and paper mode in one place, where they once lived on the Settings page. */
export function LimitsPanel() {
  const [loaded, put] = useLoad<SettingsView>("/api/settings");
  const goals = usePoll<GoalsView>("/api/goals", 20_000);
  if (loaded.state === "loading") return <p className="lbl">Loading…</p>;
  if (loaded.state === "error") return <p className="card lbl">{"Couldn't load the limits. Check that the app is running, then reload."}</p>;
  return (
    <div className="stack">
      <LimitsForm s={loaded.data} onSaved={put} goals={goals} />
      <AlertsForm s={loaded.data} onSaved={put} />
      <PaperMode s={loaded.data} onSaved={put} />
    </div>
  );
}
