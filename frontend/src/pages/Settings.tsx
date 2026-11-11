import { useState, type FormEvent } from "react";
import { ApiError, sendJson, useLoad } from "../api/client";
import type { AccountsView, AiUsageView, LiveState, SettingsView } from "../api/types";
import { AiUsage } from "../components/AiUsage";
import { SourceStatus } from "../components/SourceStatus";

type Problems = Record<string, string>;
type Saved = { state: "idle" } | { state: "saving" } | { state: "saved" } | { state: "failed"; messages: string[] };

const POSITIVE = /^\d+(\.\d+)?$/;
const WHOLE = /^\d+$/;
const HHMM = /^([01]\d|2[0-3]):[0-5]\d$/;

function Field(props: {
  id: string; label: string; value: string; onChange: (v: string) => void; error?: string;
  hint?: string; type?: string; inputMode?: "decimal" | "numeric";
}) {
  const hintId = `${props.id}-hint`;
  const errId = `${props.id}-err`;
  return (
    <div className="field">
      <label htmlFor={props.id}>{props.label}</label>
      <input
        id={props.id}
        type={props.type ?? "text"}
        inputMode={props.inputMode}
        value={props.value}
        onChange={(e) => props.onChange(e.target.value)}
        aria-invalid={props.error ? true : undefined}
        aria-describedby={[props.hint ? hintId : "", props.error ? errId : ""].filter(Boolean).join(" ") || undefined}
      />
      {props.hint && <span className="lbl" id={hintId}>{props.hint}</span>}
      {props.error && <span className="problem" id={errId}>{props.error}</span>}
    </div>
  );
}

function Result({ saved, what }: { saved: Saved; what: string }) {
  return (
    <>
      <div role="status" className="muted">
        {saved.state === "saving" ? "Saving." : saved.state === "saved" ? `${what} saved.` : ""}
      </div>
      {saved.state === "failed" && (
        <div role="alert" className="problem">
          {saved.messages.map((m) => <div key={m}>{m}</div>)}
        </div>
      )}
    </>
  );
}

async function save(body: unknown, set: (s: Saved) => void, onDone: (s: SettingsView) => void) {
  set({ state: "saving" });
  try {
    onDone(await sendJson<SettingsView>("PATCH", "/api/settings", body));
    set({ state: "saved" });
  } catch (e) {
    const messages = e instanceof ApiError && e.messages.length ? e.messages : ["Couldn't save. Try again in a moment."];
    set({ state: "failed", messages });
  }
}

function GoalsRiskForm({ settings, onSaved }: { settings: SettingsView; onSaved: (s: SettingsView) => void }) {
  const init = () => ({
    daily: settings.goals.daily_pct, weekly: settings.goals.weekly_pct, monthly: settings.goals.monthly_pct,
    loss: settings.risk.daily_loss_limit_pct, pdt: settings.risk.pdt_warn_equity,
  });
  const [v, setV] = useState(init);
  const [problems, setProblems] = useState<Problems>({});
  const [saved, setSaved] = useState<Saved>({ state: "idle" });
  const set = (k: keyof ReturnType<typeof init>) => (x: string) => setV((o) => ({ ...o, [k]: x }));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const found: Problems = {};
    const above0 = (k: string, label: string, text: string) => {
      if (!POSITIVE.test(text.trim()) || Number(text) <= 0) found[k] = `${label} must be a number above 0.`;
    };
    above0("daily", "Daily goal", v.daily);
    above0("weekly", "Weekly goal", v.weekly);
    above0("monthly", "Monthly goal", v.monthly);
    above0("loss", "Daily loss limit", v.loss);
    if (!POSITIVE.test(v.pdt.trim())) found.pdt = "Warning level must be a number, 0 or more.";
    setProblems(found);
    if (Object.keys(found).length) return;
    void save(
      {
        goals: { daily_pct: v.daily.trim(), weekly_pct: v.weekly.trim(), monthly_pct: v.monthly.trim() },
        risk: { daily_loss_limit_pct: v.loss.trim(), pdt_warn_equity: v.pdt.trim() },
      },
      setSaved,
      onSaved,
    );
  };

  return (
    <form className="card form" onSubmit={submit} noValidate aria-labelledby="gr-h">
      <h2 className="h" id="gr-h">Goals and risk</h2>
      <div className="fields">
        <Field id="g-daily" label="Daily goal (%)" inputMode="decimal" value={v.daily} onChange={set("daily")} error={problems.daily} />
        <Field id="g-weekly" label="Weekly goal (%)" inputMode="decimal" value={v.weekly} onChange={set("weekly")} error={problems.weekly} />
        <Field id="g-monthly" label="Monthly goal (%)" inputMode="decimal" value={v.monthly} onChange={set("monthly")} error={problems.monthly} />
        <Field id="r-loss" label="Daily loss limit (%)" inputMode="decimal" value={v.loss} onChange={set("loss")} error={problems.loss} hint="Percent of start-of-day equity." />
        <Field id="r-pdt" label="Day-trading warning below equity ($)" inputMode="decimal" value={v.pdt} onChange={set("pdt")} error={problems.pdt} />
      </div>
      <button type="submit" className="btn btn-primary" disabled={saved.state === "saving"}>Save goals and risk</button>
      <Result saved={saved} what="Goals and risk" />
    </form>
  );
}

function AlertsForm({ settings, onSaved }: { settings: SettingsView; onSaved: (s: SettingsView) => void }) {
  const a = settings.alerts;
  const [v, setV] = useState({
    perHour: String(a.max_per_hour), cooldown: String(a.cooldown_minutes),
    start: a.quiet_start ?? "", end: a.quiet_end ?? "",
  });
  const [problems, setProblems] = useState<Problems>({});
  const [saved, setSaved] = useState<Saved>({ state: "idle" });
  const set = (k: keyof typeof v) => (x: string) => setV((o) => ({ ...o, [k]: x }));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const found: Problems = {};
    if (!WHOLE.test(v.perHour.trim())) found.perHour = "Alerts per hour must be a whole number, 0 or more.";
    if (!WHOLE.test(v.cooldown.trim())) found.cooldown = "Cooldown must be a whole number of minutes, 0 or more.";
    if (v.start && !HHMM.test(v.start)) found.start = "Quiet hours start must be a time like 22:00.";
    if (v.end && !HHMM.test(v.end)) found.end = "Quiet hours end must be a time like 07:00.";
    if (!found.start && !found.end && Boolean(v.start) !== Boolean(v.end)) {
      found.quiet = "Set both quiet hours times, or leave both empty.";
    }
    setProblems(found);
    if (Object.keys(found).length) return;
    void save(
      {
        alerts: {
          max_per_hour: Number(v.perHour), cooldown_minutes: Number(v.cooldown),
          quiet_start: v.start || null, quiet_end: v.end || null,
        },
      },
      setSaved,
      onSaved,
    );
  };

  return (
    <form className="card form" onSubmit={submit} noValidate aria-labelledby="al-h">
      <h2 className="h" id="al-h">Alerts</h2>
      <div className="fields">
        <Field id="a-hour" label="Alerts per hour (most)" inputMode="numeric" value={v.perHour} onChange={set("perHour")} error={problems.perHour} />
        <Field id="a-cool" label="Cooldown between repeats (minutes)" inputMode="numeric" value={v.cooldown} onChange={set("cooldown")} error={problems.cooldown} />
        <Field id="a-qs" type="time" label="Quiet hours start" value={v.start} onChange={set("start")} error={problems.start} hint="New York time." />
        <Field id="a-qe" type="time" label="Quiet hours end" value={v.end} onChange={set("end")} error={problems.end} hint="Can cross midnight." />
      </div>
      {problems.quiet && <div className="problem" role="alert">{problems.quiet}</div>}
      <button type="submit" className="btn btn-primary" disabled={saved.state === "saving"}>Save alerts</button>
      <Result saved={saved} what="Alerts" />
    </form>
  );
}

function Forms() {
  const [loaded, put] = useLoad<SettingsView>("/api/settings");
  if (loaded.state === "loading") return <p className="muted">Loading settings.</p>;
  if (loaded.state === "error") {
    return <p className="card muted">{"Couldn't load settings. Check that the app is running, then reload."}</p>;
  }
  const done = (s: SettingsView) => put(s);
  return (
    <>
      <GoalsRiskForm settings={loaded.data} onSaved={done} />
      <AlertsForm settings={loaded.data} onSaved={done} />
    </>
  );
}

function AccountKinds() {
  const [loaded, setLoaded] = useLoad<AccountsView>("/api/accounts");
  const [error, setError] = useState<string | null>(null);
  if (loaded.state !== "ready") return null;
  const set = async (id: string, kind: "regular" | "day" | "practice") => {
    setError(null);
    try {
      setLoaded(await sendJson<AccountsView>("POST", "/api/accounts/kind", { id, kind }));
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't save that. Try again.");
    }
  };
  const rename = async (id: string, name: string, before: string) => {
    if (name.trim() === before) return;
    setError(null);
    try {
      setLoaded(await sendJson<AccountsView>("POST", "/api/accounts/name", { id, name }));
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't save that name. Try again.");
    }
  };
  const rows = loaded.data.accounts;
  return (
    <section className="card" aria-labelledby="acct-h">
      <h2 className="h" id="acct-h">Accounts</h2>
      <p className="lbl">Name your accounts (Robinhood only sends the number) and mark which ones you day trade in. The Portfolio tab groups its totals and calendar by this.</p>
      {rows.length === 0 && <p className="muted">Accounts appear after the first sync. A new Robinhood account shows up here on the next sync, marked New until you pick its type.</p>}
      <ul className="plain acct-list">
        {rows.map((a) => (
          <li key={a.id} className="row">
            <span className="acct-id">
              <input
                className="acct-name" aria-label={`Name for account ${a.id}`} placeholder="Give it a name"
                defaultValue={a.name ?? ""} maxLength={30}
                onBlur={(e) => rename(a.id, e.target.value, a.name ?? "")}
                onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
              />
              <span className="lbl">{a.id}</span>
            </span>
            {a.is_new && <span className="chip firing" title={`First seen ${a.first_seen ?? "recently"}`}>New · choose a type</span>}
            <div className="pills" role="group" aria-label={`Type of account ${a.id}`}>
              <button type="button" className="pill-btn" aria-pressed={a.kind === "regular"} onClick={() => set(a.id, "regular")}>Regular</button>
              <button type="button" className="pill-btn" aria-pressed={a.kind === "day"} onClick={() => set(a.id, "day")}>Day trading</button>
              <button type="button" className="pill-btn" aria-pressed={a.kind === "practice"} onClick={() => set(a.id, "practice")}>Practice</button>
            </div>
          </li>
        ))}
      </ul>
      {error && <p className="note down" role="alert">{error}</p>}
    </section>
  );
}

function PaperMode() {
  const [loaded, setLoaded] = useLoad<SettingsView>("/api/settings");
  if (loaded.state !== "ready") return null;
  const paper = loaded.data.signals.paper_mode;
  const toggle = async () => {
    const warning = "Switch to real signals? Results will count as real trades. Only do this after comparing live results with the backtests.";
    if (paper && !window.confirm(warning)) return;
    setLoaded(await sendJson<SettingsView>("PATCH", "/api/settings", { signals: { paper_mode: !paper } }));
  };
  return (
    <section className="card" aria-labelledby="paper-h">
      <h2 className="h" id="paper-h">Paper mode</h2>
      <p>{paper ? "On: signals are labelled Practice while you compare them with the backtests." : "Off: new signals count as real."}</p>
      <div className="actions"><button type="button" onClick={toggle}>{paper ? "Switch to real signals" : "Back to paper mode"}</button></div>
    </section>
  );
}

export function Settings({ live }: { live: LiveState }) {
  const [usage] = useLoad<AiUsageView>("/api/ai/usage");
  return (
    <main className="page" id="main">
      <h1>Settings</h1>
      <div className="stack">
        <div className="forms">
          <Forms />
        </div>
        <div className="split">
          <section className="card" aria-labelledby="src-h">
            <h2 className="h" id="src-h">Data sources</h2>
            <SourceStatus status={live.status} />
          </section>
          <section className="card" aria-labelledby="ai-h">
            <h2 className="h" id="ai-h">AI usage</h2>
            <AiUsage usage={usage} />
          </section>
        </div>
        <AccountKinds />
        <PaperMode />
        <section className="card" aria-labelledby="safe-h">
          <h2 className="h" id="safe-h">Safeguards</h2>
          <p>
            {"The Robinhood token isn't read-only at the server. This app only reads, but the token itself could place orders if it leaked."}
          </p>
          <ul>
            <li>Keep the Agentic account at $0.</li>
            <li>Turn on trade approvals in Robinhood.</li>
            <li>To revoke access, disconnect in the Robinhood app.</li>
          </ul>
        </section>
      </div>
    </main>
  );
}
