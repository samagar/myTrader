import { useEffect, useState } from "react";
import { getJson } from "../api/client";
import type { EquityPoint, LiveState } from "../api/types";
import { DayHeatmap } from "../components/DayHeatmap";
import { EquityChart, type ChartData } from "../components/EquityChart";
import { GoalCard } from "../components/GoalCard";
import { RegimeBanner } from "../components/RegimeBanner";
import { EstimateTag, MarketNote, SyncNote, dayWords, pnlEstimateReasons, sentence } from "../components/bits";
import { DASH, formatMoney, formatPct, signOf } from "../lib/format";

const RANGES = [
  { id: "1m", label: "1M", words: "last month" },
  { id: "3m", label: "3M", words: "last 3 months" },
  { id: "ytd", label: "YTD", words: "year to date" },
] as const;

function useHistory(range: string, tradingDay: string | undefined): ChartData {
  const [data, setData] = useState<ChartData>({ state: "loading" });
  useEffect(() => {
    let current = true;
    getJson<EquityPoint[]>(`/api/equity-history?range=${range}`).then(
      (points) => current && setData({ state: "ready", points }),
      () => current && setData({ state: "error" }),
    );
    return () => {
      current = false;
    };
  }, [range, tradingDay]);
  return data;
}

function Equity({ live }: { live: LiveState }) {
  const [range, setRange] = useState<(typeof RANGES)[number]>(RANGES[0]);
  const p = live.portfolio;
  const history = useHistory(range.id, p?.trading_day);
  const reasons = p && p.equity != null ? pnlEstimateReasons(p) : [];
  const sign = signOf(p?.day_pnl);
  const tone = sign === 1 ? "up" : sign === -1 ? "down" : "";
  const day = dayWords(p?.trading_day);
  return (
    <section className="card" aria-labelledby="equity-h">
      <div className="row top">
        <div>
          <h2 className="h" id="equity-h">Total equity</h2>
          <div className="big num" data-testid="equity">{formatMoney(p?.equity)}</div>
          <div data-testid="day-pnl-block" className="pnl-line">
            {p?.day_pnl != null ? (
              <div>
                <span className={`pnl ${tone}`} data-testid="day-pnl">
                  {formatMoney(p.day_pnl, { signed: true, cents: true })}
                </span>{" "}
                <span className={tone}>({formatPct(p.day_pnl_pct, { signed: true })})</span>{" "}
                <span className="lbl">{day}</span>
              </div>
            ) : (
              <span className="lbl">
                {sentence(day)}: {DASH}.{" "}
                {p?.equity == null
                  ? "Waiting for the first sync."
                  : p?.realized_failed
                    ? "Realized P&L couldn't be read."
                    : "Not enough data to work out day P&L yet."}
              </span>
            )}
            {reasons.length > 0 && p?.day_pnl != null && <div><EstimateTag reasons={reasons} /></div>}
            {p?.day_pnl != null && (
              <div className="lbl">
                {p.realized_failed
                  ? "Realized P&L couldn't be read, so the split below is incomplete."
                  : `${formatMoney(p.realized_today, { signed: true })} closed trades, ${formatMoney(p.open_day_pnl, { signed: true })} open`}
              </div>
            )}
            {p?.baseline_approximate && (
              <div className="lbl warn">Numbers since the last close may cover more than one day.</div>
            )}
          </div>
          <SyncNote status={live.status} syncedAt={p?.synced_at ?? null} />
          <MarketNote status={live.status} />
        </div>
        <div className="seg" role="group" aria-label="Account value range">
          {RANGES.map((r) => (
            <button key={r.id} type="button" className="seg-btn" aria-pressed={r.id === range.id} onClick={() => setRange(r)}>
              {r.label}
            </button>
          ))}
        </div>
      </div>
      <h3 className="chart-title">Account value</h3>
      <p className="lbl chart-note">Includes deposits and withdrawals.</p>
      <EquityChart data={history} rangeLabel={range.words} liveEquity={p?.equity} today={p?.trading_day} />
    </section>
  );
}

function Goals({ live }: { live: LiveState }) {
  const g = live.goals;
  if (!g) {
    return (
      <section className="card" aria-labelledby="goals-h">
        <h2 className="h" id="goals-h">Goals</h2>
        <p className="muted">Goals appear after the first sync.</p>
      </section>
    );
  }
  const used = formatMoney(g.loss_limit_used_usd, { cents: true });
  const limit = formatMoney(g.loss_limit_usd, { cents: true });
  // Only on a known, complete number in a live session. An estimate shows the plain line instead.
  const lossHit = g.alerts_allowed && g.loss_limit_hit;
  const goalHit = g.alerts_allowed && g.goal_hit;
  return (
    <section className="card goals" aria-labelledby="goals-h">
      <h2 className="h" id="goals-h">Goals</h2>
      <GoalCard goal={g.today} unknownReason="Today's P&L is not known yet." />
      <GoalCard goal={g.week} unknownReason="No finished days to count yet." />
      <GoalCard goal={g.month} unknownReason="No finished days to count yet." />
      <div className="callout" role="status">
        {lossHit ? (
          <strong className="down">Loss limit reached ({used} of {limit})</strong>
        ) : goalHit ? (
          <strong className="up">Goal hit, lock it in</strong>
        ) : (
          <span>Loss limit: {used} of {limit} used.</span>
        )}
        {lossHit && goalHit && <div><strong className="up">Goal hit, lock it in</strong></div>}
      </div>
    </section>
  );
}

export function Home({ live }: { live: LiveState }) {
  return (
    <main className="page" id="main">
      <h1>Home</h1>
      <div className="stack">
        <RegimeBanner regime={live.regime} />
        <div className="split">
          <Equity live={live} />
          <Goals live={live} />
        </div>
        <section className="card" aria-labelledby="hm-h">
          <div className="row">
            <h2 className="h" id="hm-h">This month</h2>
            <span className="lbl">Daily P&amp;L %</span>
          </div>
          <DayHeatmap days={live.goals?.calendar ?? []} />
        </section>
      </div>
    </main>
  );
}
