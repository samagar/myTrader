import { useState } from "react";
import { usePoll } from "../api/client";
import type { AutopilotView, PaperView } from "../api/types";
import { dailySummary, SPAN_LABEL, spanFirstDay, type DayLine, type Span } from "../lib/dailySummary";
import { formatMoney, isNegative } from "../lib/format";
import { dayHeading } from "../lib/when";

type Who = "all" | "auto" | "manual";
const WHO: [Who, string][] = [["all", "All accounts"], ["auto", "Autopilot"], ["manual", "Manual practice"]];
const SPANS: Span[] = ["today", "week", "month", "all"];
const MAX_ROWS = 60;
const fixed = (v: number) => v.toFixed(2);

function Money({ v, zeroDash = false }: { v: number; zeroDash?: boolean }) {
  if (zeroDash && v === 0) return <span className="lbl">—</span>;
  return <b className={`num ${isNegative(fixed(v)) ? "down" : v > 0 ? "up" : ""}`}>{formatMoney(fixed(v), { signed: true, cents: true })}</b>;
}

type Row = DayLine & { who: "Autopilot" | "Manual" };

/** Day by day: trades placed, profit and loss from what closed that day, the net realized, and what is still
 *  open from that day's trades (not realized yet). Pick the time span and the account. */
export function DailySummary() {
  const [span, setSpan] = useState<Span>("week");
  const [who, setWho] = useState<Who>("all");
  const auto = usePoll<AutopilotView>("/api/autopilot", 30_000);
  const manual = usePoll<PaperView>("/api/paper", 30_000);

  const first = spanFirstDay(span);
  const ready = (who === "manual" || auto !== null) && (who === "auto" || manual !== null);
  const rows: Row[] = [
    ...(who !== "manual" && auto ? dailySummary(auto.account.open, auto.account.closed).map((d) => ({ ...d, who: "Autopilot" as const })) : []),
    ...(who !== "auto" && manual ? dailySummary(manual.open, manual.closed).map((d) => ({ ...d, who: "Manual" as const })) : []),
  ].filter((d) => first === null || d.day >= first)
    .sort((a, b) => (a.day === b.day ? a.who.localeCompare(b.who) : a.day < b.day ? 1 : -1));
  const sum = (f: (d: Row) => number) => rows.reduce((t, d) => t + f(d), 0);

  return (
    <section className="card stack tight" aria-label="Daily summary">
      <h2 className="h">Daily summary</h2>
      <div className="tr-chips" role="group" aria-label="Time span">
        {SPANS.map((s) => <button key={s} type="button" className="chip-button" aria-pressed={span === s} onClick={() => setSpan(s)}>{SPAN_LABEL[s]}</button>)}
      </div>
      <div className="tr-chips" role="group" aria-label="Account">
        {WHO.map(([id, label]) => <button key={id} type="button" className="chip-button" aria-pressed={who === id} onClick={() => setWho(id)}>{label}</button>)}
      </div>
      <p className="lbl">Profit and loss are from trades that closed that day. Not realized is what is still open from that day's trades, at today's prices.</p>
      {!ready && <p className="lbl">Loading…</p>}
      {ready && rows.length === 0 && <p className="lbl">No trades in this span.</p>}
      {ready && rows.length > 0 && (
        <div className="ap-scroll">
          <table className="ap-table">
            <thead><tr><th>Day</th><th>Account</th><th>Placed</th><th>Profit</th><th>Loss</th><th>Realized</th><th>Not realized</th></tr></thead>
            <tbody>
              {rows.slice(0, MAX_ROWS).map((d) => (
                <tr key={`${d.day}${d.who}`}>
                  <td><b>{dayHeading(d.day)}</b></td>
                  <td className="lbl">{d.who}</td>
                  <td className="num">{d.placed}</td>
                  <td><Money v={d.profit} zeroDash /></td>
                  <td><Money v={d.loss} zeroDash /></td>
                  <td><Money v={d.realized} zeroDash /></td>
                  <td>{d.open ? <span title={`${d.open} still open from this day`}><Money v={d.unrealized} /></span> : <span className="lbl">—</span>}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td><b>Total</b></td><td />
                <td className="num"><b>{sum((d) => d.placed)}</b></td>
                <td><Money v={sum((d) => d.profit)} zeroDash /></td><td><Money v={sum((d) => d.loss)} zeroDash /></td>
                <td><Money v={sum((d) => d.realized)} zeroDash /></td><td><Money v={sum((d) => d.unrealized)} zeroDash /></td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </section>
  );
}
