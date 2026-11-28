import { useEffect, useState } from "react";
import { ApiError, getJson, request, sendJson } from "../api/client";
import type { AutopilotDay, AutopilotView, FeedbackItem, FeedbackView, RuleRow, RulesView, StrategiesView, StrategyCard, StrategyRun } from "../api/types";
import { PostMortemDrawer } from "../components/PostMortem";
import { LimitsPanel } from "../components/LimitsPanel";
import { RunSummary } from "../components/RunSummary";
import { SearchField } from "../components/SearchField";
import { Select } from "../components/Select";
import { SideSheet } from "../components/SideSheet";
import { TrackRecord } from "../components/TrackRecord";
import { DailySummary } from "../components/DailySummary";
import { StrategyPerformance } from "../components/StrategyPerformance";
import { TradeLessons } from "../components/TradeLessons";
import { StrategyForm } from "../components/StrategyForm";
import { formatMoney, isNegative } from "../lib/format";
import { dayHeading, etDay, etTime } from "../lib/when";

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
export function Curve({ points, tall = false }: { points: string[]; tall?: boolean }) {
  if (points.length < 2) return <div className={`st-curve empty lbl${tall ? " tall" : ""}`}>No curve yet</div>;
  const v = points.map(Number);
  const lo = Math.min(...v, 0), hi = Math.max(...v, 0), span = hi - lo || 1;
  const path = v.map((n, i) => `${Math.round((i / (v.length - 1)) * 200)},${Math.round(40 - ((n - lo) / span) * 36)}`).join(" ");
  const zero = Math.round(40 - ((0 - lo) / span) * 36);
  return (
    <svg className={`st-curve${tall ? " tall" : ""}`} viewBox="0 0 200 44" preserveAspectRatio="none" role="img" aria-label="Running profit and loss">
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

/** The sizing a strategy trades by: the rule book's values, held back by the strategy's own limits. */
function sizing(card: StrategyCard | undefined, rules: RulesView | null) {
  const n = (key: string, fallback: number) => parseFloat(rules?.rules.find((r) => r.key === key)?.value ?? "") || fallback;
  let risk = n("risk_pct", 1), most = n("max_new_trades", 8), big = n("max_position_pct", 35);
  const lim = card?.limits;
  if (lim?.risk_factor) risk = Math.max(0.25, risk * Number(lim.risk_factor));
  if (lim?.max_new_trades != null) most = Math.min(most, lim.max_new_trades);
  if (lim?.max_position_pct != null) big = Math.min(big, lim.max_position_pct);
  return { risk, most, big };
}

type Group = "strategies" | "configs" | "reports";
type Filter = "all" | Group;
const FILTERS: [Filter, string][] = [["all", "All"], ["strategies", "Strategies"], ["configs", "Configs"], ["reports", "Reports"]];
const TAG: Record<Group, string> = { strategies: "Strategy", configs: "Config", reports: "Report" };
const ENTRIES = [
  { id: "schedule", group: "configs", title: "Schedule", sub: "Which approach runs on which day." },
  { id: "limits", group: "configs", title: "Limits and alerts", sub: "Daily goal and loss limit in dollars, trades a day, risk per trade, and alerts." },
  { id: "rules", group: "configs", title: "Rules in force", sub: "The rule book Autopilot trades by." },
  { id: "performance", group: "reports", title: "Performance by strategy", sub: "Trades, win rate, profit and drawdown, for the span you pick." },
  { id: "scorecard", group: "reports", title: "Practice scorecard", sub: "Which kinds of trade have paid, and a rule idea." },
  { id: "record", group: "reports", title: "Track record", sub: "Win rate and R for the engine, you, and each setup." },
  { id: "plan", group: "reports", title: "Latest plan", sub: "What Autopilot planned and placed most recently." },
  { id: "daily", group: "reports", title: "Daily summary", sub: "Placed, profit, loss, realized and not realized, Autopilot and Manual apart." },
] as const satisfies readonly { id: string; group: Exclude<Group, "strategies">; title: string; sub: string }[];

const FEEDBACK_KIND: Record<FeedbackItem["kind"], string> = {
  went_wrong: "Went wrong", why: "Why", learning: "Learned", suggestion: "Suggested change", lesson: "Autopilot lesson", note: "Note",
};

function FeedbackList({ items, onRemove, label }: { items: FeedbackItem[]; onRemove: (id: string) => void; label: string }) {
  return (
    <ul className="plain st-feedback" aria-label={label}>
      {items.map((f) => (
        <li key={f.id} className="st-fb">
          <span className={`st-fb-kind ${f.kind}`}>{FEEDBACK_KIND[f.kind]}</span>
          <span className="st-fb-text">{f.text}</span>
          <span className="lbl st-fb-day">{dayHeading(f.day).replace(/^(\w{3}), /, "")}</span>
          <button type="button" className="st-fb-x" aria-label={`Remove feedback: ${f.text}`} title="Remove" onClick={() => onRemove(f.id)}>✕</button>
        </li>
      ))}
    </ul>
  );
}

/** A strategy's description trimmed to about a line and a half for the list. */
const oneLiner = (note: string) => (note.length > 110 ? `${note.slice(0, 107).trimEnd()}…` : note);

const statLine = (c: StrategyCard) => (c.stats.trades ? `${c.stats.trades} trades · ${pct(c.stats.win_rate)} win · ${formatMoney(c.stats.net, { signed: true, cents: false })}` : "No trades yet");

export function Strategy() {
  const [view, setView] = useState<AutopilotView | null>(null);
  const [review, setReview] = useState(false);
  const [showRules, setShowRules] = useState(false);
  const [rules, setRules] = useState<RulesView | null>(null);
  const [strategies, setStrategies] = useState<StrategiesView | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<FeedbackView | null>(null);
  const [moreGeneral, setMoreGeneral] = useState(false);
  const [runs, setRuns] = useState<StrategyRun[]>([]);
  const [lastRun, setLastRun] = useState<StrategyRun | null>(null);
  const [runState, setRunState] = useState<"idle" | "confirm" | "running">("idle");
  const [runError, setRunError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [oneDay, setOneDay] = useState({ day: "", strategy: "swing" });

  useEffect(() => {
    let live = true;
    const load = () => {
      getJson<AutopilotView>("/api/autopilot").then((v) => live && setView(v), () => {});
      // these were read once; a read that failed (the app restarting) is simply tried again on the next round
      getJson<RulesView>("/api/autopilot/rules").then((v) => live && setRules(v), () => {});
      getJson<StrategiesView>("/api/autopilot/strategies").then((v) => live && setStrategies(v), () => {});
    };
    load();
    const t = setInterval(load, 15_000);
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
  const chosen = picked ?? strategies?.schedule.today ?? cards[0]?.id ?? null;
  const current: StrategyCard | undefined = cards.find((c) => c.id === chosen);
  const other = ENTRIES.find((o) => o.id === chosen);
  const size = sizing(current, rules);
  const feedbackFor = current?.id;
  const loadFeedback = (id: string) => getJson<FeedbackView>(`/api/autopilot/feedback?strategy=${id}`).then(setFeedback, () => setFeedback(null));
  useEffect(() => {
    if (feedbackFor) void loadFeedback(feedbackFor);
  }, [feedbackFor, review]); // eslint-disable-line react-hooks/exhaustive-deps
  const removeFeedback = async (id: string) => {
    try { await request(`/api/autopilot/feedback/${encodeURIComponent(id)}`, { method: "DELETE" }); } catch { setError("Couldn't remove that."); }
    if (feedbackFor) void loadFeedback(feedbackFor);
  };
  const own = feedback?.items ?? [];
  useEffect(() => {
    setLastRun(null); setRunState("idle"); setRunError(null);
    if (feedbackFor) getJson<StrategyRun[]>(`/api/autopilot/strategies/${feedbackFor}/runs`).then(setRuns, () => setRuns([]));
  }, [feedbackFor]);
  const runNow = async (id: string) => {
    setRunState("running"); setRunError(null);
    try {
      const run = await sendJson<StrategyRun>("POST", `/api/autopilot/strategies/${id}/run`, {});
      setLastRun(run);
      setRuns((old) => [run, ...old.filter((r) => r.id !== run.id)]);
    } catch (e) {
      setRunError(e instanceof ApiError ? e.messages.join(" ") : "The run did not finish. Try again.");
    } finally {
      setRunState("idle");
    }
  };
  const value = (key: string) => rules?.rules.find((r) => r.key === key)?.value ?? "";
  const a = view?.account;
  const today = view?.days[0];
  const name = (id: string) => cards.find((c) => c.id === id)?.name ?? id;

  if (!view) return <main className="page" id="main"><p className="lbl">Loading…</p></main>;

  const rulesPanel = (
    <>
      <p className="lbl">The rule book. A strategy can hold these back further on its days, never loosen them.</p>
      {error && <p className="note down" role="alert">{error}</p>}
      {!rules && <p className="lbl">Loading…</p>}
      <ul className="plain st-rules">{rules?.rules.map((r) => <RuleLine key={r.key} r={r} onSet={setRule} />)}</ul>
      {rules && rules.log.length > 0 && (
        <>
          <h3 className="tr-day">Recent changes</h3>
          <ul className="plain">{rules.log.slice(0, 6).map((l, i) => <li key={i} className="lbl">{etDay(l.at)} · {l.label}: {l.old} to {l.new}</li>)}</ul>
        </>
      )}
    </>
  );

  const names = cards.map((c) => c.name);
  const idOf = (n: string) => cards.find((c) => c.name === n)?.id ?? "";
  const nameOf = (id: string | null) => (id ? name(id) : "Default");
  const scheduleCard = strategies && (
    <section className="card st-sched" aria-label="Schedule">
      <h2 className="h">Schedule</h2>
      <p className="lbl">Autopilot reads this each morning at 9:15 ET. A date beats a weekday, and a weekday beats the default.</p>
      <div className="st-today">
        <span className="lbl tr-cap">Today runs</span>
        <b>{name(strategies.schedule.today)}</b>
      </div>
      <h3 className="tr-day">Every week</h3>
      <div className="st-week">
        <div className="st-slot main"><Select label="Default" options={names} value={nameOf(strategies.schedule.default)} onPick={(n) => schedule("default", idOf(n))} /></div>
        {WEEK.map((w, i) => (
          <div key={w} className="st-slot"><Select label={WEEK_LABEL[i]} options={["Default", ...names]} value={nameOf(strategies.schedule.weekdays[i])} onPick={(n) => schedule(w, n === "Default" ? null : idOf(n))} /></div>
        ))}
      </div>
      <h3 className="tr-day">One day only</h3>
      <div className="st-oneday">
        <label className="st-datebox"><span className="lbl tr-cap">Day</span>
          <input type="date" aria-label="Day" value={oneDay.day} onChange={(e) => setOneDay({ ...oneDay, day: e.target.value })} />
        </label>
        <div className="st-slot"><Select label="Strategy for that day" options={names} value={nameOf(oneDay.strategy)} onPick={(n) => setOneDay({ ...oneDay, strategy: idOf(n) })} /></div>
        <button type="button" className="btn btn-primary" disabled={!oneDay.day} onClick={() => schedule(oneDay.day, oneDay.strategy)}>Set</button>
      </div>
      {strategies.schedule.days.length > 0 && (
        <ul className="plain st-days" aria-label="Upcoming one-day choices">
          {strategies.schedule.days.map((d) => (
            <li key={d.day} className="st-daychip"><span><b>{dayHeading(d.day)}</b> · {name(d.strategy)}</span> <button type="button" className="chip-btn" aria-label={`Remove ${d.day}`} onClick={() => schedule(d.day, null)}>Remove</button></li>
          ))}
        </ul>
      )}
    </section>
  );

  const planCard = today ? (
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
  ) : <p className="card lbl">No plan yet.</p>;

  const entries = [
    ...cards.map((c) => ({ id: c.id, group: "strategies" as Group, title: c.name, sub: oneLiner(c.note), meta: statLine(c), badge: c.active_today ? "Today" : undefined, custom: c.custom, search: `${c.name} ${c.note}` })),
    ...ENTRIES.map((o) => ({ id: o.id as string, group: o.group as Group, title: o.title, sub: o.sub, meta: "", badge: undefined, custom: false, search: `${o.title} ${o.sub}` })),
  ];
  const q = query.trim().toLowerCase();
  const shown = entries.filter((e) => (filter === "all" || e.group === filter) && (!q || `${e.title} ${e.search}`.toLowerCase().includes(q)));
  const count = (f: Filter) => (f === "all" ? entries.length : entries.filter((e) => e.group === f).length);
  const isDefault = strategies?.schedule.default === current?.id;
  const removeCustom = async (id: string) => {
    setError(null);
    try {
      setStrategies(await sendJson<StrategiesView>("DELETE", `/api/autopilot/strategies/${id}`));
      setPicked(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't remove it.");
    }
  };

  const strategyDetail = current && (
    <article className="stack learn-article" aria-label={current.name}>
      <div className="row-gap">
        {current.active_today && <span className="chip today-chip">Today</span>}
        {current.custom && <span className="chip">Custom</span>}
      </div>
      <h2 className="hero-title">{current.name}</h2>
      <p className="lead">{current.note}</p>
      <div className="row-gap st-actions">
        {isDefault ? <span className="chip today-chip">This is the default</span> : <button type="button" className="btn btn-primary" onClick={() => schedule("default", current.id)}>Use as default</button>}
        <button type="button" className="btn btn-sm" onClick={() => setPicked("schedule")}>Schedule it for certain days</button>
        {current.custom && <button type="button" className="btn btn-sm" onClick={() => removeCustom(current.id)}>Delete this strategy</button>}
        {runState === "idle" && <button type="button" className="btn btn-sm" onClick={() => setRunState("confirm")}>Run now on practice account</button>}
        {runState === "running" && <span className="lbl" role="status">Sonnet is planning and the orders are being placed…</span>}
      </div>
      {runState === "confirm" && (
        <div className="st-runbar" aria-label="Run now">
          <span className="lbl">Place practice orders now under {current.name}? Sonnet plans them, which uses a little of the AI budget. Practice money only.</span>
          <button type="button" className="btn btn-sm btn-primary" onClick={() => runNow(current.id)}>Place orders</button>
          <button type="button" className="btn btn-sm" onClick={() => setRunState("idle")}>Cancel</button>
        </div>
      )}
      {runError && <p className="note down" role="alert">{runError}</p>}
      {lastRun && lastRun.strategy === current.id && <RunSummary run={lastRun} />}
      {current.stats.curve.length > 1 && <Curve points={current.stats.curve} tall />}
      <div className="st-tiles">
        <div className="st-tile"><span className="lbl tr-cap">Net</span>{current.stats.trades ? <Money v={current.stats.net} /> : <b>—</b>}</div>
        <div className="st-tile"><span className="lbl tr-cap">Win rate</span><b className="num">{pct(current.stats.win_rate)}</b></div>
        <div className="st-tile"><span className="lbl tr-cap">Trades</span><b className="num">{current.stats.trades}</b></div>
        <div className="st-tile"><span className="lbl tr-cap">Profit factor</span><b className="num">{current.stats.profit_factor ?? "—"}</b></div>
        <div className="st-tile"><span className="lbl tr-cap">Max drawdown</span>{current.stats.trades ? <Money v={current.stats.max_drawdown} /> : <b>—</b>}</div>
        <div className="st-tile"><span className="lbl tr-cap">Avg R</span><b className="num">{current.stats.expectancy_r ?? "—"}</b></div>
      </div>
      {a && a.stats.trades < 20 && <p className="lbl st-note">Only {a.stats.trades} closed trades so far in all, so these numbers are early signs, not proof.</p>}
      {current.custom && current.review && (
        <section className="card" aria-label="Sonnet's review">
          <h3 className="h">Sonnet's review</h3>
          <p>{current.review}</p>
        </section>
      )}
      <section className="card" aria-label="In plain terms">
        <h3 className="h">{current.name}, in plain terms</h3>
        <ul className="plain st-plain">
          <li><span className="lbl tr-cap">Picks ideas</span>Daily chart trend, overnight news, and enough room to move, from today's idea list, and what past post-mortems taught.</li>
          {current.styles.includes("day") && <li><span className="lbl tr-cap">Day trades</span>Wait {value("orb_minutes") || "10min"} for the opening range, then enter only on a break in the direction Sonnet bet. Stop at the other side of the range, target {value("orb_reward") || "1.5x"} the stop distance.</li>}
          {current.styles.includes("swing") && <li><span className="lbl tr-cap">Swing trades</span>Entered at the open and held up to 5 sessions under a stop and target.</li>}
          <li><span className="lbl tr-cap">Size</span>Risk {size.risk}% of the account at the stop, at most {size.big}% in one position, {size.most} new trades a day.</li>
          <li><span className="lbl tr-cap">Stands aside</span>Long day trades on gap-down stocks when the market gaps down, and breaks against Sonnet's bet.</li>
        </ul>
      </section>
      {runs.filter((r) => r.id !== lastRun?.id).length > 0 && (
        <section className="card st-runs" aria-label="Earlier runs">
          <details className="st-fold">
            <summary><span className="h">Earlier runs</span><span className="lbl">· {runs.filter((r) => r.id !== lastRun?.id).length}</span></summary>
            {runs.filter((r) => r.id !== lastRun?.id).slice(0, 5).map((r) => (
              <details key={r.id} className="st-run-old">
                <summary>{dayHeading(etDay(r.ran_at))} · {etTime(r.ran_at)} <span className="lbl">· {r.totals.placed} {r.totals.placed === 1 ? "order" : "orders"}, {formatMoney(r.totals.cost, { cents: false })} invested</span></summary>
                <RunSummary run={r} heading={false} />
              </details>
            ))}
          </details>
        </section>
      )}
      <section className="card st-fb-card" aria-label="Feedback">
        <details className="st-fold">
          <summary>
            <span className="h">Feedback</span>
            <span className="lbl">from days this strategy ran{feedback ? ` · ${own.length} ${own.length === 1 ? "item" : "items"}` : ""}</span>
          </summary>
          {feedback === null && <p className="lbl">Loading…</p>}
          {feedback && own.length === 0 && <p className="lbl">Nothing yet. It fills in after a post-mortem or an Autopilot day under {current.name}.</p>}
          {own.length > 0 && <FeedbackList items={moreGeneral ? own : own.slice(0, 5)} onRemove={removeFeedback} label={`${current.name} feedback`} />}
          {own.length > 5 && <button type="button" className="btn btn-sm" onClick={() => setMoreGeneral(!moreGeneral)}>{moreGeneral ? "Show fewer" : `Show all ${own.length}`}</button>}
        </details>
      </section>
    </article>
  );

  return (
    <main className="page strategy" id="main">
      <div className="ap-head">
        <div>
          <h1 className="page-title">Strategy</h1>
          <p className="lbl">How Autopilot trades and what to change. Practice money only; nothing touches Robinhood.</p>
        </div>
        <div className="row-gap">
          <button type="button" className="btn btn-sm" onClick={() => setShowRules(true)}>Rules in force</button>
          <button type="button" className="btn btn-sm btn-primary" onClick={() => setReview(true)}>Post-mortem</button>
        </div>
      </div>
      {review && <PostMortemDrawer onClose={() => setReview(false)} />}
      {showRules && (
        <SideSheet title="Rules in force" onClose={() => setShowRules(false)}>
          {rulesPanel}
        </SideSheet>
      )}
      {view.unavailable && <p className="note down" role="alert">{view.unavailable}</p>}
      {error && !showRules && chosen !== "rules" && <p className="note down" role="alert">{error}</p>}

      <div className="learn-split">
        <aside className="learn-list-panel" aria-label="Strategy library">
          <SearchField label="Search strategies" placeholder="Search strategies, rules, reports…" value={query} onValue={setQuery} />
          <div className="learn-tags" role="group" aria-label="Show">
            {FILTERS.map(([id, label]) => (
              <button key={id} type="button" className="chip-button" aria-pressed={filter === id} onClick={() => setFilter(id)}>
                {label} <span className="count">{count(id)}</span>
              </button>
            ))}
          </div>
          <ul className="plain learn-list" aria-label="All entries">
            <li>
              <button type="button" className="learn-row add" aria-current={chosen === "new"} onClick={() => setPicked("new")}>
                <span className="learn-row-top"><b>+ Add strategy</b></span>
                <span className="learn-row-sub">Write your own, have Sonnet review it, and keep it.</span>
              </button>
            </li>
            {shown.map((e) => (
              <li key={e.id}>
                <button type="button" className="learn-row" aria-current={chosen === e.id} onClick={() => setPicked(e.id)}>
                  <span className="learn-row-top"><b>{e.title}</b><span className="learn-row-pills">{e.badge && <span className="chip today-chip">{e.badge}</span>}<span className="chip learn-pill">{e.custom ? "Custom" : TAG[e.group]}</span></span></span>
                  <span className="learn-row-sub">{e.sub}</span>
                  {e.meta && <span className="learn-row-meta">{e.meta}</span>}
                </button>
              </li>
            ))}
            {shown.length === 0 && <li className="lbl">Nothing matches.</li>}
          </ul>
        </aside>
        <div className="learn-detail">
          {chosen === "new" ? <StrategyForm onSaved={(id, v) => { setStrategies(v); setPicked(id); setFilter("all"); }} />
            : other?.id === "schedule" ? scheduleCard
            : other?.id === "limits" ? <LimitsPanel />
            : other?.id === "rules" ? <section className="card" aria-label="Rules in force"><h2 className="h">Rules in force</h2>{rulesPanel}</section>
            : other?.id === "scorecard" ? <TradeLessons />
            : other?.id === "record" ? <TrackRecord />
            : other?.id === "performance" ? <StrategyPerformance /> : other?.id === "plan" ? planCard : other?.id === "daily" ? <DailySummary /> : strategyDetail ?? <p className="card lbl">Pick an entry on the left.</p>}
        </div>
      </div>
    </main>
  );
}
