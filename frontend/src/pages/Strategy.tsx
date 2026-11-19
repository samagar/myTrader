import { useEffect, useMemo, useState } from "react";
import { ApiError, getJson, sendJson, usePoll } from "../api/client";
import type { AutopilotDay, AutopilotView, LearningNote, RuleRow, RulesView, StrategiesView, StrategyCard } from "../api/types";
import { PostMortemModal } from "../components/PostMortem";
import { formatMoney, isNegative } from "../lib/format";
import { dayHeading, etDay } from "../lib/when";

const STATUS: Record<AutopilotDay["status"], string> = {
  planned: "Planned, orders go in at the open",
  executed: "Orders placed",
  skipped: "Skipped",
  failed: "Failed",
};
const WEEK = ["mon", "tue", "wed", "thu", "fri"] as const;
const WEEK_LABEL = ["Mon", "Tue", "Wed", "Thu", "Fri"];

function Money({ v }: { v: string | null }) {
  if (v === null) return <span>—</span>;
  return <b className={`num ${isNegative(v) ? "down" : Number(v) > 0 ? "up" : ""}`}>{formatMoney(v, { signed: true, cents: true })}</b>;
}

const numeric = (r: RuleRow) => (r.value === "off" ? "0" : String(parseFloat(r.value)));
const pct = (v: string | null) => (v === null ? "—" : `${Math.round(Number(v) * 100)}%`);

/** A small line of the running total, green when it ends above where it began and red when below. */
export function Curve({ points }: { points: string[] }) {
  if (points.length < 2) return <div className="st-curve empty lbl">No curve yet</div>;
  const v = points.map(Number);
  const lo = Math.min(...v, 0), hi = Math.max(...v, 0), span = hi - lo || 1;
  const path = v.map((n, i) => `${Math.round((i / (v.length - 1)) * 200)},${Math.round(40 - ((n - lo) / span) * 36)}`).join(" ");
  const zero = Math.round(40 - ((0 - lo) / span) * 36);
  return (
    <svg className="st-curve" viewBox="0 0 200 44" preserveAspectRatio="none" role="img" aria-label="Running profit and loss">
      <line x1="0" x2="200" y1={zero} y2={zero} stroke="var(--border)" strokeDasharray="3 3" />
      <polyline points={path} fill="none" stroke={v[v.length - 1] >= 0 ? "var(--up)" : "var(--down)"} strokeWidth="2" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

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
          <span className="lbl">{r.value.replace(/^[0-9.]+/, "")}</span>
          {draft !== numeric(r) && <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => save(draft)}>Save</button>}
        </span>
      )}
    </li>
  );
}

/** What a strategy changes about the plain-terms text, given the rule book's values. */
function sizing(id: string, rules: RulesView | null) {
  const n = (key: string, fallback: number) => parseFloat(rules?.rules.find((r) => r.key === key)?.value ?? "") || fallback;
  let risk = n("risk_pct", 1), most = n("max_new_trades", 8), big = n("max_position_pct", 35);
  if (id === "defensive") { risk = Math.max(0.25, risk * 0.5); most = Math.min(most, 4); big = Math.min(big, 20); }
  return { risk, most, big };
}

export function Strategy() {
  const [view, setView] = useState<AutopilotView | null>(null);
  const [review, setReview] = useState(false);
  const [rules, setRules] = useState<RulesView | null>(null);
  const [strategies, setStrategies] = useState<StrategiesView | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [oneDay, setOneDay] = useState({ day: "", strategy: "swing" });
  const notes = usePoll<LearningNote[]>("/api/learn/notes", 30_000);

  useEffect(() => {
    let live = true;
    const load = () => getJson<AutopilotView>("/api/autopilot").then((v) => live && setView(v), () => {});
    load();
    const t = setInterval(load, 15_000);
    getJson<RulesView>("/api/autopilot/rules").then((v) => live && setRules(v), () => {});
    getJson<StrategiesView>("/api/autopilot/strategies").then((v) => live && setStrategies(v), () => {});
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
  const schedule = async (when: string, strategy: string | null) => {
    setError(null);
    try {
      setStrategies(await sendJson<StrategiesView>("POST", "/api/autopilot/schedule", { when, strategy }));
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't change the schedule.");
    }
  };

  const cards = strategies?.strategies ?? [];
  const current: StrategyCard | undefined = cards.find((c) => c.id === (picked ?? strategies?.schedule.today)) ?? cards[0];
  const size = sizing(current?.id ?? "orb", rules);
  const value = (key: string) => rules?.rules.find((r) => r.key === key)?.value ?? "";
  const a = view?.account;
  const today = view?.days[0];
  const learnings = useMemo(() => (notes ?? []).filter((n) => n.source === "postmortem").slice(0, 5), [notes]);
  const name = (id: string) => cards.find((c) => c.id === id)?.name ?? id;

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
      {error && <p className="note down" role="alert">{error}</p>}

      <section className="st-cards" aria-label="Strategies">
        {cards.map((c) => (
          <button key={c.id} type="button" className={`card st-card${current?.id === c.id ? " on" : ""}`} aria-pressed={current?.id === c.id} onClick={() => setPicked(c.id)}>
            <span className="row top"><b>{c.name}</b>{c.active_today && <span className="side buy">Today</span>}</span>
            <Curve points={c.stats.curve} />
            <span className="st-stats">
              <span><span className="lbl tr-cap">Net</span><Money v={c.stats.trades ? c.stats.net : null} /></span>
              <span><span className="lbl tr-cap">Win rate</span><b className="num">{pct(c.stats.win_rate)}</b></span>
              <span><span className="lbl tr-cap">Trades</span><b className="num">{c.stats.trades}</b></span>
            </span>
          </button>
        ))}
      </section>
      {a && a.stats.trades < 20 && <p className="lbl st-note">Only {a.stats.trades} closed trades so far in all, so these curves are early signs, not proof.</p>}

      <div className="st-two">
        <section className="card" aria-label="In plain terms">
          <h2 className="h">{current?.name ?? "Strategy"}, in plain terms</h2>
          <p className="lbl">{current?.note}</p>
          <ul className="plain st-plain">
            <li><span className="lbl tr-cap">Picks ideas</span>Daily chart trend, overnight news, and enough room to move, from today's idea list.</li>
            {current?.id !== "swing" && <li><span className="lbl tr-cap">Day trades</span>Wait {value("orb_minutes") || "10min"} for the opening range, then enter only on a break in the direction Sonnet bet. Stop at the other side of the range, target {value("orb_reward") || "1.5x"} the stop distance.</li>}
            <li><span className="lbl tr-cap">Swing trades</span>Entered at the open and held up to 5 sessions under a stop and target.</li>
            <li><span className="lbl tr-cap">Size</span>Risk {size.risk}% of the account at the stop, at most {size.big}% in one position, {size.most} new trades a day.</li>
            <li><span className="lbl tr-cap">Stands aside</span>Long day trades on gap-down stocks when the market gaps down, and breaks against Sonnet's bet.</li>
          </ul>
        </section>
        <section className="card" aria-label="Rules in force">
          <h2 className="h">Rules in force</h2>
          <p className="lbl">The rule book. A strategy can hold these back further on its days, never loosen them.</p>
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

      {strategies && (
        <section className="card" aria-label="Schedule">
          <h2 className="h">Schedule</h2>
          <p className="lbl">Autopilot reads this each morning at 9:15 ET. A date beats a weekday, and a weekday beats the default.</p>
          <div className="st-week">
            <label className="st-day"><span className="lbl tr-cap">Default</span>
              <select aria-label="Default strategy" value={strategies.schedule.default} onChange={(e) => schedule("default", e.target.value)}>
                {cards.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </label>
            {WEEK.map((w, i) => (
              <label key={w} className="st-day"><span className="lbl tr-cap">{WEEK_LABEL[i]}</span>
                <select aria-label={`${WEEK_LABEL[i]} strategy`} value={strategies.schedule.weekdays[i] ?? ""} onChange={(e) => schedule(w, e.target.value || null)}>
                  <option value="">Default</option>
                  {cards.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </label>
            ))}
          </div>
          <div className="st-oneday">
            <span className="lbl tr-cap">One day only</span>
            <input type="date" aria-label="Day" value={oneDay.day} onChange={(e) => setOneDay({ ...oneDay, day: e.target.value })} />
            <select aria-label="Strategy for that day" value={oneDay.strategy} onChange={(e) => setOneDay({ ...oneDay, strategy: e.target.value })}>
              {cards.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            <button type="button" className="btn btn-sm" disabled={!oneDay.day} onClick={() => schedule(oneDay.day, oneDay.strategy)}>Set</button>
          </div>
          {strategies.schedule.days.length > 0 && (
            <ul className="plain st-days" aria-label="Upcoming one-day choices">
              {strategies.schedule.days.map((d) => (
                <li key={d.day}>{dayHeading(d.day)} · <b>{name(d.strategy)}</b> <button type="button" className="chip-btn" aria-label={`Remove ${d.day}`} onClick={() => schedule(d.day, null)}>Remove</button></li>
              ))}
            </ul>
          )}
          <p className="lbl">Today runs <b>{name(strategies.schedule.today)}</b>.</p>
        </section>
      )}

      {strategies && (
        <section className="card st-perf" aria-label="Performance by strategy">
          <h2 className="h">Performance by strategy</h2>
          <div className="ap-scroll">
            <table className="ap-table">
              <thead><tr><th>Strategy</th><th>Trades</th><th>Win rate</th><th>Net P&amp;L</th><th>Profit factor</th><th>Max drawdown</th><th>Avg R</th></tr></thead>
              <tbody>
                {cards.map((c) => (
                  <tr key={c.id}>
                    <td><b>{c.name}</b></td><td className="num">{c.stats.trades}</td><td className="num">{pct(c.stats.win_rate)}</td>
                    <td>{c.stats.trades ? <Money v={c.stats.net} /> : "—"}</td>
                    <td className="num">{c.stats.profit_factor ?? "—"}</td>
                    <td>{c.stats.trades ? <Money v={c.stats.max_drawdown} /> : "—"}</td>
                    <td className="num">{c.stats.expectancy_r ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {today && (
        <section className="card ap-today" aria-label="Latest plan">
          <h2 className="h">{dayHeading(today.day)} <span className={`ap-status ${today.status}`}>{STATUS[today.status]}</span>{today.plan.strategy && <span className="lbl"> · {name(today.plan.strategy)}</span>}</h2>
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
