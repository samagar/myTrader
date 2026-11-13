import { useState } from "react";
import { SearchField } from "../components/SearchField";
import { usePoll } from "../api/client";
import type { AccountsView, LiveState } from "../api/types";
import { HarvestPanel } from "../components/HarvestPanel";
import { SymbolPanel } from "../components/TickerSearch";
import { GroupCard } from "../components/AccountTiles";
import { DayCalendar } from "../components/DayCalendar";
import { Goals } from "../components/Goals";
import { PerformanceChart } from "../components/PerformanceChart";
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

type Pill = "all" | "regular" | "day";
const PILLS: { id: Pill; label: string }[] = [
  { id: "all", label: "All" },
  { id: "regular", label: "Regular" },
  { id: "day", label: "Day trading" },
];

export function Portfolio({ live }: { live: LiveState }) {
  const p = live.portfolio;
  const status = live.status;
  const accounts = usePoll<AccountsView>("/api/accounts", 10000);
  const [open, setOpen] = useState(true);
  const [pill, setPill] = useState<Pill>("all");
  const [filter, setFilter] = useState("");
  const [harvest, setHarvest] = useState(false);
  const [symbol, setSymbol] = useState<string | null>(null);
  const all = p?.positions ?? [];
  const kindOf = new Map((accounts?.accounts ?? []).map((a) => [a.id, a.kind]));
  const q = filter.trim().toLowerCase();
  const positions = all.filter(
    (x) =>
      (pill === "all" || x.accounts.some((a) => kindOf.get(a) === pill)) &&
      (!q || x.symbol.toLowerCase().includes(q)),
  );
  const distance = minusWhole(p?.equity, PDT_LINE);
  const shorts = positions.filter((x) => isNegative(x.qty)).length;
  const reasons = p ? pnlEstimateReasons(p) : [];
  const issue = robinhoodIssue(status);
  const day = dayWords(p?.trading_day);
  return (
    <main className="page" id="main">
      <div className="row">
        <h1>Portfolio</h1>
        <button type="button" className="icon-btn" onClick={() => setHarvest(true)}>Tax-loss harvest</button>
      </div>
      <div className="portfolio-layout">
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
          <PerformanceChart />
          <div className="group-row">
            <GroupCard id="grp-all" title="All accounts" g={accounts?.all ?? null} />
            <GroupCard id="grp-day" title="Day trading accounts" g={accounts?.day ?? null} />
          </div>
          <DayCalendar view={accounts} />
          <section className="card" aria-labelledby="hold-h">
            <div className="row">
              <button type="button" className="fold" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
                <span aria-hidden="true">{open ? "▾" : "▸"}</span>
                <h2 className="h" id="hold-h">All holdings now</h2>
              </button>
              <span className="lbl">
                {plural(positions.length, "position", "positions")}
                {shorts > 0 ? ` · ${shorts} short` : ""}
              </span>
            </div>
            {open && (
              <>
                <div className="hold-tools">
                  <div className="pills" role="group" aria-label="Account type">
                    {PILLS.map((x) => (
                      <button key={x.id} type="button" className="pill-btn" aria-pressed={pill === x.id} onClick={() => setPill(x.id)}>{x.label}</button>
                    ))}
                  </div>
                  <SearchField label="Filter holdings" placeholder="Filter by symbol…" value={filter} onValue={setFilter} />
                </div>
                {all.length === 0 ? (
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
                ) : positions.length === 0 ? (
                  <p className="muted">No holdings match.</p>
                ) : (
                  <HoldingsTable positions={positions} />
                )}
              </>
            )}
          </section>
        </div>
        <aside className="stack summary" aria-label="Summary">
          <h2 className="h">Summary</h2>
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
          {p?.baseline_approximate && <p className="note">Numbers since the last close may cover more than one day.</p>}
          {live.goals?.pdt_warning && (
            <p className="note bad" role="alert">
              <strong>Pattern day trader warning.</strong> Equity is close to the $25,000 day-trading line. Check the rules before day trading.
            </p>
          )}
          <Goals live={live} />
          {accounts && accounts.accounts.length > 0 && (
            <section className="card" aria-label="Accounts">
              <h3 className="h">Accounts</h3>
              <ul className="plain acct-list">
                {accounts.accounts.map((a) => (
                  <li key={a.id} className="row">
                    <span><b>{a.name ?? a.id}</b>{a.name && <span className="lbl"> {a.id}</span>} <span className="tag">{a.kind === "day" ? "Day" : "Regular"}</span></span>
                    <span className="num">{formatMoney(a.equity)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </aside>
      </div>
      {harvest && <HarvestPanel onClose={() => setHarvest(false)} onOpen={(s) => { setHarvest(false); setSymbol(s); }} />}
      {symbol && <SymbolPanel symbol={symbol} onClose={() => setSymbol(null)} onChange={() => {}} />}
    </main>
  );
}
