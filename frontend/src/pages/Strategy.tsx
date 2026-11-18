import { useEffect, useMemo, useState } from "react";
import { ApiError, getJson, sendJson, usePoll } from "../api/client";
import type { AutopilotDay, AutopilotView, LearningNote, RuleRow, RulesView } from "../api/types";
import { PostMortemModal } from "../components/PostMortem";
import { formatMoney, isNegative } from "../lib/format";
import { dayHeading, etDay } from "../lib/when";

const STATUS: Record<AutopilotDay["status"], string> = {
  planned: "Planned, orders go in at the open",
  executed: "Orders placed",
  skipped: "Skipped",
  failed: "Failed",
};

function Money({ v }: { v: string | null }) {
  if (v === null) return <span>—</span>;
  return <b className={`num ${isNegative(v) ? "down" : Number(v) > 0 ? "up" : ""}`}>{formatMoney(v, { signed: true, cents: true })}</b>;
}

const numeric = (r: RuleRow) => (r.value === "off" ? "0" : String(parseFloat(r.value)));

function RuleLine({ r, onSet }: { r: RuleRow; onSet: (key: string, value: string) => Promise<void> }) {
  const [draft, setDraft] = useState(numeric(r));
  const [busy, setBusy] = useState(false);
  useEffect(() => setDraft(numeric(r)), [r.value]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async (value: string) => {
    setBusy(true);
    try { await onSet(r.key, value); } finally { setBusy(false); }
  };
  return (
    <li className="st-rule">
      <span>{r.label}{r.changed && <span className="lbl"> · default {r.default}</span>}</span>
      {r.kind === "bool" ? (
        <button type="button" className="chip-button" aria-pressed={r.value === "on"} disabled={busy} onClick={() => save(r.value === "on" ? "off" : "on")}>{r.value === "on" ? "On" : "Off"}</button>
      ) : (
        <span className="st-edit">
          <input type="number" step="any" aria-label={r.label} value={draft} onChange={(e) => setDraft(e.target.value)} />
          <span className="lbl">{r.value.replace(/[0-9.]/g, "") === "off" ? "" : r.value.replace(/^[0-9.]+/, "")}</span>
          {draft !== numeric(r) && <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => save(draft)}>Save</button>}
        </span>
      )}
    </li>
  );
}

export function Strategy() {
  const [view, setView] = useState<AutopilotView | null>(null);
  const [review, setReview] = useState(false);
  const [rules, setRules] = useState<RulesView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const notes = usePoll<LearningNote[]>("/api/learn/notes", 30_000);

  useEffect(() => {
    let live = true;
    const load = () => getJson<AutopilotView>("/api/autopilot").then((v) => live && setView(v), () => {});
    load();
    const t = setInterval(load, 15_000);
    getJson<RulesView>("/api/autopilot/rules").then((v) => live && setRules(v), () => {});
    return () => { live = false; clearInterval(t); };
  }, []);

  const setRule = async (key: string, value: string) => {
    setError(null);
    try {
      const next = await sendJson<RulesView & { change: unknown }>("POST", "/api/autopilot/rules", { key, value, reason: "Changed on the Strategy page" });
      setRules({ rules: next.rules, log: next.log });
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't change that rule.");
    }
  };

  const value = (key: string) => rules?.rules.find((r) => r.key === key)?.value ?? "";
  const a = view?.account;
  const today = view?.days[0];
  const learnings = useMemo(() => (notes ?? []).filter((n) => n.source === "postmortem").slice(0, 5), [notes]);

  if (!view) return <main className="page" id="main"><p className="lbl">Loading…</p></main>;
  return (
    <main className="page strategy" id="main">
      <div className="ap-head">
        <div>
          <h1 className="page-title">Strategy</h1>
          <p className="lbl">How Autopilot trades, what it learned, and what to change. Practice money only; nothing touches Robinhood.</p>
        </div>
        <button type="button" className="btn btn-sm btn-primary" onClick={() => setReview(true)}>Post-mortem</button>
      </div>
      {review && <PostMortemModal onClose={() => setReview(false)} />}
      {view.unavailable && <p className="note down" role="alert">{view.unavailable}</p>}

      <section className="st-cards" aria-label="Strategies">
        <article className="card st-card on" aria-label="Opening range plus trend">
          <div className="row top"><b>Opening range plus trend</b><span className="side buy">Active</span></div>
          <p className="lbl">Sonnet picks ideas each morning. Day trades wait for the opening range, then enter on a break in the bet direction.</p>
          {a && (
            <div className="st-stats">
              <div><span className="lbl tr-cap">Realized</span><Money v={a.realized} /></div>
              <div><span className="lbl tr-cap">Win rate</span><b className="num">{a.stats.win_rate !== null ? `${Math.round(Number(a.stats.win_rate) * 100)}%` : "—"}</b></div>
              <div><span className="lbl tr-cap">Closed trades</span><b className="num">{a.stats.trades}</b></div>
            </div>
          )}
        </article>
        <article className="card st-card" aria-label="More approaches">
          <b>More approaches</b>
          <p className="lbl">Swing only, defensive, and a schedule by day need engine support that isn't built yet. Today the rules below are the way to shape it.</p>
        </article>
      </section>
      {a && a.stats.trades < 20 && <p className="lbl st-note">Only {a.stats.trades} closed trades so far, so results here are early signs, not proof.</p>}

      <div className="st-two">
        <section className="card" aria-label="In plain terms">
          <h2 className="h">In plain terms</h2>
          <ul className="plain st-plain">
            <li><span className="lbl tr-cap">Picks ideas</span>Daily chart trend, overnight news, and enough room to move, from today's idea list.</li>
            <li><span className="lbl tr-cap">Day trades</span>Wait {value("orb_minutes") || "10min"} for the opening range, then enter only on a break in the direction Sonnet bet. Stop at the other side of the range, target {value("orb_reward") || "1.5x"} the stop distance.</li>
            <li><span className="lbl tr-cap">Swing trades</span>Entered at the open and held up to 5 sessions under a stop and target.</li>
            <li><span className="lbl tr-cap">Size</span>Risk {value("risk_pct") || "1%"} of the account at the stop, at most {value("max_position_pct") || "35%"} in one position, {value("max_new_trades") || "8"} new trades a day.</li>
            <li><span className="lbl tr-cap">Stands aside</span>Long day trades on gap-down stocks when the market gaps down, and breaks against Sonnet's bet.</li>
          </ul>
        </section>
        <section className="card" aria-label="Rules in force">
          <h2 className="h">Rules in force</h2>
          {error && <p className="note down" role="alert">{error}</p>}
          {!rules && <p className="lbl">Loading…</p>}
          <ul className="plain st-rules">{rules?.rules.map((r) => <RuleLine key={r.key} r={r} onSet={setRule} />)}</ul>
          {rules && rules.log.length > 0 && (
            <>
              <h3 className="tr-day">Recent changes</h3>
              <ul className="plain">{rules.log.slice(0, 4).map((l, i) => <li key={i} className="lbl">{etDay(l.at)} · {l.label}: {l.old} to {l.new}</li>)}</ul>
            </>
          )}
        </section>
      </div>

      {today && (
        <section className="card ap-today" aria-label="Latest plan">
          <h2 className="h">{dayHeading(today.day)} <span className={`ap-status ${today.status}`}>{STATUS[today.status]}</span></h2>
          {today.summary && <p>{today.summary}</p>}
          {today.note && <p className="lbl">{today.note}</p>}
          <ul className="ap-plan">
            {(today.plan.trades ?? []).map((t) => {
              const r = today.results.find((x) => x.action === "open" && x.symbol === t.symbol);
              const lean = t.style === "day" && !r?.ok;
              const side = r?.ok && r.side ? r.side : t.side;
              return (
                <li key={t.symbol}>
                  <b>{t.symbol}</b> <span className={`side ${side === "long" ? "buy" : "short"}`}>{side === "long" ? "Long" : "Short"}{lean ? " (lean)" : ""}</span> <span className="lbl">{t.style === "swing" ? "Swing" : "Day"}</span>
                  {r && (r.ok ? <span className="up"> · {r.qty} shares at ${Number(r.entry).toFixed(2)}</span> : r.waiting ? <span className="lbl"> · waiting for the opening range to break</span> : <span className="down"> · not placed: {r.note}</span>)}
                  <div className="lbl">{t.reason}</div>
                </li>
              );
            })}
            {(today.plan.closes ?? []).map((c) => <li key={`c${c.symbol}`}><b>Close {c.symbol}</b> <div className="lbl">{c.reason}</div></li>)}
            {(today.plan.trades ?? []).length === 0 && (today.plan.closes ?? []).length === 0 && today.status !== "failed" && <li className="lbl">No trades planned.</li>}
          </ul>
        </section>
      )}

      <div className="st-two">
        <section className="card" aria-label="Learnings">
          <h2 className="h">Learnings from post-mortems</h2>
          {learnings.length === 0 && <p className="lbl">None saved yet. Run a post-mortem after the close and save it.</p>}
          <ul className="plain">{learnings.map((n) => <li key={n.id} className="st-note-row">{n.text}<div className="lbl">{etDay(n.created_at)}</div></li>)}</ul>
        </section>
        <section className="card" aria-label="Earlier days">
          <h2 className="h">Earlier days</h2>
          <ul className="plain ap-days">
            {view.days.slice(1, 8).map((d) => (
              <li key={d.day}><b>{dayHeading(d.day)}</b> <span className={`ap-status ${d.status}`}>{STATUS[d.status]}</span> <div className="lbl">{d.summary || d.note}</div></li>
            ))}
            {view.days.length <= 1 && <li className="lbl">Nothing earlier yet.</li>}
          </ul>
        </section>
      </div>
    </main>
  );
}
