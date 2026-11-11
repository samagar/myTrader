import { usePoll } from "../api/client";
import type { AccountsView, IndicativePlan, PaperView, SettingsView } from "../api/types";
import { formatMoney } from "../lib/format";

interface Line { who: string; shares: number; cost: number; risk: number }

/** Shares worth taking on this idea: the account's risk budget (risk per trade, as a share of
 *  equity) divided by what each share loses if the stop is hit. Capped by what the account holds. */
export function sizeFor(equity: number, cash: number, pct: number, entry: number, stop: number): { shares: number; cost: number; risk: number } {
  const each = Math.abs(entry - stop);
  if (!(each > 0) || !(entry > 0) || !(equity > 0)) return { shares: 0, cost: 0, risk: 0 };
  const byRisk = Math.floor((equity * pct) / 100 / each);
  const byCash = Math.floor(cash / entry);
  const shares = Math.max(0, Math.min(byRisk, byCash));
  return { shares, cost: shares * entry, risk: shares * each };
}

export function SizeIdea({ plan, side }: { plan: IndicativePlan; side: "buy" | "short" }) {
  const settings = usePoll<SettingsView>("/api/settings", 300_000);
  const accounts = usePoll<AccountsView>("/api/accounts", 60_000);
  const paper = usePoll<PaperView>("/api/paper", 30_000);
  const pct = Number(settings?.signals?.risk_per_trade_pct ?? NaN);
  if (!Number.isFinite(pct)) return null;
  const entry = Number(plan.entry);
  const stop = Number(plan.stop);
  const lines: Line[] = [];
  for (const a of (accounts?.accounts ?? []).filter((x) => x.kind === "day")) {
    const eq = Number(a.equity);
    lines.push({ who: a.name?.trim() || `Account ${a.id.slice(-4)}`, ...sizeFor(eq, eq, pct, entry, stop) });
  }
  if (paper) lines.push({ who: "Practice", ...sizeFor(Number(paper.equity), Number(paper.cash), pct, entry, stop) });
  if (lines.length === 0) return null;
  const verb = side === "buy" ? "Buy" : "Short";
  return (
    <div className="size-idea" role="group" aria-label="Shares to trade">
      <h3 className="h">How many shares</h3>
      <ul className="plain">
        {lines.map((l) => (
          <li key={l.who}>
            <b>{l.who}</b>
            <span>{l.shares > 0 ? `${verb} about ${l.shares.toLocaleString("en-US")} shares` : "Too small to size"}</span>
            <span className="lbl">{l.shares > 0 ? `${formatMoney(String(l.cost), { cents: true })} in · risks ${formatMoney(String(l.risk), { cents: true })}` : ""}</span>
          </li>
        ))}
      </ul>
      <p className="lbl note">Risks {pct}% of the account if the stop is hit: shares = that amount ÷ (entry − stop). Re-check against the live price.</p>
    </div>
  );
}
