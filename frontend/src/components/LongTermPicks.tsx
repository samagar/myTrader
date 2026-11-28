import { useEffect, useState } from "react";
import { getJson } from "../api/client";
import type { LongTermPick, LongTermView } from "../api/types";

type Kind = "stocks" | "etfs";

const money = (v: string) => `$${Number(v).toFixed(2)}`;
const span = (m: number) => (m >= 24 ? `${(m / 12).toFixed(1).replace(/\.0$/, "")} years` : `${m} months`);
const STATUS = { buy_zone: "Buy zone now", wait_pullback: "Wait for a pullback", wait_trend: "Wait: below 200-day" } as const;
const KEY_FACTS = ["Profit margin", "Revenue growth", "Debt to equity", "Forward P/E"];

/** One short range for how long the target might take, with the detail in the tooltip. */
export function timeText(time: LongTermPick["plan"]["time"]): { text: string; title: string } {
  const months = [time.analyst_months, time.pace_months].filter((m): m is number => !!m).sort((a, b) => a - b);
  if (months.length === 0) return { text: "Not enough history", title: "Too little price history to estimate how long the target might take." };
  const lo = months[0], hi = months[months.length - 1];
  const parts = [];
  if (time.analyst_months) parts.push(`${span(time.analyst_months)} on the analysts' horizon`);
  if (time.pace_months && time.pace_pct) parts.push(`${span(time.pace_months)} at its own ${time.pace_label} pace (${Number(time.pace_pct).toFixed(0)}% a year)`);
  return { text: lo === hi ? `about ${span(lo)}` : hi < 24 ? `${lo} to ${hi} months` : `${span(lo)} to ${span(hi)}`, title: `${parts.join("; ")}. It can take longer, or never.` };
}

function Pick({ p, rank, kind }: { p: LongTermPick; rank: number; kind: Kind }) {
  const q = p.plan;
  const facts = kind === "stocks" ? p.facts.filter((f) => KEY_FACTS.some((k) => f.startsWith(k))) : p.facts.slice(0, 3);
  const time = timeText(q.time);
  return (
    <li className="lt-card">
      <div className="lt-head">
        <span className="lt-rank" aria-hidden="true">{rank}</span>
        <div>
          <b className="lt-sym">{p.symbol}</b> <span className="lt-name">{p.name}</span>
          <div className="lbl">${Number(p.price).toFixed(2)} · {p.sector}</div>
        </div>
        <span className="lt-score" title="Score out of 100">{p.score}</span>
      </div>
      <ul className="lt-facts plain">{facts.map((f) => <li key={f}>{f}</li>)}</ul>
      <span className={`lt-status ${q.status}`} title={q.status_text}>{STATUS[q.status]}</span>
      <dl className="lt-plan" aria-label={`${p.symbol} entry and target`}>
        <dt>Entry</dt><dd>{money(q.entry_low)} to {money(q.entry_high)}</dd>
        <dt>Target</dt><dd title={q.target_note}>{q.target ? <>{money(q.target)} <span className="up">+{Number(q.upside_pct).toFixed(0)}%</span></> : "None above price"}</dd>
        {q.target && <><dt>Time</dt><dd title={time.title}>{time.text}</dd></>}
        <dt>Re-check below</dt><dd>{money(q.review_below)} <span className="down">−{Number(q.downside_pct).toFixed(0)}%</span></dd>
      </dl>
      {p.flags.length > 0 && <p className="lt-flag">⚠ {p.flags[0]}</p>}
    </li>
  );
}

/** For investing, not trading: large established companies and low-cost funds that score best on published numbers. */
export function LongTermPicks() {
  const [view, setView] = useState<LongTermView | null>(null);
  const [failed, setFailed] = useState(false);
  const [kind, setKind] = useState<Kind>("stocks");

  useEffect(() => {
    let live = true;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const load = () => getJson<LongTermView>("/api/longterm").then(
      (v) => { if (live) { setView(v); setFailed(false); } },
      () => { if (live) { setFailed(true); retry = setTimeout(load, 15_000); } }, // try again soon, e.g. while the server restarts
    );
    load();
    const t = setInterval(load, 3_600_000);
    return () => { live = false; clearInterval(t); clearTimeout(retry); };
  }, []);

  return (
    <section className="lt" aria-label="Long-term picks">
      <h2>Long-term picks</h2>
      <p className="lt-intro">For holding, not day trading. A screen of published numbers, not advice.</p>
      <div className="filters" role="group" aria-label="Kind of pick">
        <button type="button" className="chip-button" aria-pressed={kind === "stocks"} onClick={() => setKind("stocks")}>Companies</button>
        <button type="button" className="chip-button" aria-pressed={kind === "etfs"} onClick={() => setKind("etfs")}>ETFs</button>
      </div>
      {!view && !failed && <p className="lt-intro">Screening about 100 names…</p>}
      {failed && !view && <p className="lt-intro">The screen could not load right now. It will try again.</p>}
      {view && (
        <>
          <ol className="lt-list plain">{view[kind].map((p, i) => <Pick key={p.symbol} p={p} rank={i + 1} kind={kind} />)}</ol>
          <details className="lt-how">
            <summary>How it works</summary>
            <p>
              Scored out of 100 on {kind === "stocks" ? "profit margin, debt, price, return on equity, growth, cash flow and steadiness" : "fee, five-year return, size, holdings' price and trend"}; at most two from one {kind === "stocks" ? "sector" : "category"}.
              Entry follows the trend. The target is {kind === "stocks" ? "the analysts' average" : "a year of its five-year average return"}.
              Re-check below is 10% under the 200-day average. Hover a value for detail. {view.note}
            </p>
          </details>
        </>
      )}
    </section>
  );
}
