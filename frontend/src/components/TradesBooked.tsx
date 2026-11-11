import { useState } from "react";
import { ApiError, sendJson, usePoll } from "../api/client";
import type { AccountsView, LiveState, PaperView } from "../api/types";
import { formatMoney } from "../lib/format";

const FILTERS = ["All", "Real", "Practice"] as const;
type Filter = (typeof FILTERS)[number];
const END = { open: "Open", target: "Hit target", stop: "Stopped out", timeout: "Timed out", manual: "Closed by you" } as const;
const tone = (v: string | null) => (v === null ? "" : Number(v) < 0 ? "down" : Number(v) > 0 ? "up" : "");

interface Row {
  key: string;
  symbol: string;
  kind: "Real" | "Practice";
  detail: string;
  pnl: string | null;
  open: boolean;
  closeId?: number;
}

/** Section 3: every trade booked. Real ones come from Robinhood; practice ones from the account
 *  you marked Practice in Settings, or from the pretend account. */
export function TradesBooked({ live, onOpen }: { live: LiveState; onOpen: (s: string) => void }) {
  const polled = usePoll<PaperView>("/api/paper", 10_000);
  const accounts = usePoll<AccountsView>("/api/accounts", 60_000);
  const [local, setLocal] = useState<PaperView | null>(null);
  const [filter, setFilter] = useState<Filter>("All");
  const [error, setError] = useState<string | null>(null);
  const paper = local ?? polled;

  const kindOf = new Map((accounts?.accounts ?? []).map((a) => [a.id, a.kind]));
  const practiceAccounts = (accounts?.accounts ?? []).filter((a) => a.kind === "practice");
  const rows: Row[] = [];
  for (const p of live.portfolio?.positions ?? []) {
    const practice = p.accounts.length > 0 && p.accounts.every((a) => kindOf.get(a) === "practice");
    rows.push({
      key: `rh-${p.symbol}`, symbol: p.symbol, kind: practice ? "Practice" : "Real", open: true,
      detail: `${Number(p.qty) < 0 ? "Short" : "Long"} · ${p.qty} shares · Robinhood ${p.accounts.join(", ")}`, pnl: p.total_pnl,
    });
  }
  for (const t of paper?.open ?? []) {
    rows.push({
      key: `pp-${t.id}`, symbol: t.symbol, kind: "Practice", open: true, closeId: t.id, pnl: t.pnl,
      detail: `${t.side === "long" ? "Long" : "Short"} · ${t.qty} shares · in $${Number(t.entry).toFixed(2)} · stop $${Number(t.stop).toFixed(2)} · target $${Number(t.target).toFixed(2)} · pretend`,
    });
  }
  for (const t of paper?.closed ?? []) {
    rows.push({
      key: `pc-${t.id}`, symbol: t.symbol, kind: "Practice", open: false, pnl: t.pnl,
      detail: `${t.side === "long" ? "Long" : "Short"} · ${END[t.state]} · ${Number(t.r_multiple ?? 0).toFixed(2)}R · pretend`,
    });
  }
  const shown = rows.filter((r) => filter === "All" || r.kind === filter);
  const balance = practiceAccounts.length > 0
    ? { label: "Practice account balance", value: practiceAccounts.reduce((s, a) => s + Number(a.equity), 0).toString() }
    : paper ? { label: "Practice balance (pretend)", value: paper.equity } : null;

  const close = async (id: number) => {
    setError(null);
    try {
      setLocal(await sendJson<PaperView>("POST", `/api/paper/${id}/close`));
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't close that. Try again.");
    }
  };

  return (
    <section className="stack tight" aria-label="Trades booked">
      <div className="toolbar">
        <h2 className="h big">Trades booked</h2>
        <div className="filters" role="group" aria-label="Filter trades">
          {FILTERS.map((f) => (
            <button key={f} type="button" className="chip-button" aria-pressed={f === filter} onClick={() => setFilter(f)}>{f}</button>
          ))}
        </div>
        {balance && <span className="lbl">{balance.label} <b className="num">{formatMoney(balance.value, { cents: true })}</b></span>}
      </div>
      {practiceAccounts.length === 0 && (
        <p className="lbl sub">Trade by hand on Robinhood. To count a Robinhood account as Practice, mark it in Settings and its trades show here tagged Practice.</p>
      )}
      {error && <p className="note down" role="alert">{error}</p>}
      {shown.length === 0 && <p className="card lbl">No trades yet. Open an idea and press Practice, or book one on Robinhood.</p>}
      <ul className="plain stack tight">
        {shown.map((r) => (
          <li key={r.key} className="trade-row">
            <button type="button" className="trade-sym" onClick={() => onOpen(r.symbol)}><b>{r.symbol}</b></button>
            <span className={`chip kind-${r.kind.toLowerCase()}`}>{r.kind}</span>
            <span className="lbl grow">{r.detail}</span>
            <b className={`num ${tone(r.pnl)}`}>{r.pnl === null ? "—" : formatMoney(r.pnl, { signed: true, cents: true })}</b>
            {r.closeId !== undefined && <button type="button" className="icon-btn" onClick={() => close(r.closeId as number)}>Close now</button>}
          </li>
        ))}
      </ul>
    </section>
  );
}
