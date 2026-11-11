import { useState } from "react";
import { ApiError, sendJson, usePoll } from "../api/client";
import type { LiveState, PaperView } from "../api/types";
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

/** Section 3: every trade booked. Real ones are your Robinhood positions (all accounts are real);
 *  Practice ones are the dummy account kept here, with pretend money on real prices. */
export function TradesBooked({ live, onOpen }: { live: LiveState; onOpen: (s: string) => void }) {
  const polled = usePoll<PaperView>("/api/paper", 10_000);
  const [local, setLocal] = useState<PaperView | null>(null);
  const [filter, setFilter] = useState<Filter>("All");
  const [error, setError] = useState<string | null>(null);
  const paper = local ?? polled;

  const rows: Row[] = [];
  for (const p of live.portfolio?.positions ?? []) {
    rows.push({
      key: `rh-${p.symbol}`, symbol: p.symbol, kind: "Real", open: true,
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
  const balance = paper ? { label: "Practice balance (pretend)", value: paper.equity } : null;

  const close = async (id: number) => {
    setError(null);
    try {
      setLocal(await sendJson<PaperView>("POST", `/api/paper/${id}/close`));
    } catch (e) {
      setError(e instanceof ApiError ? e.messages.join(" ") : "Couldn't close that. Try again.");
    }
  };

  return (
    <section className="stack tight" id="trades-booked" aria-label="Trades booked">
      <div className="toolbar">
        <h2 className="h big">Trades booked</h2>
        <div className="filters" role="group" aria-label="Filter trades">
          {FILTERS.map((f) => (
            <button key={f} type="button" className="chip-button" aria-pressed={f === filter} onClick={() => setFilter(f)}>{f}</button>
          ))}
        </div>
        {balance && <span className="lbl">{balance.label} <b className="num">{formatMoney(balance.value, { cents: true })}</b></span>}
      </div>
      <p className="lbl sub">Real trades are your Robinhood positions, read from the app. Practice trades are the dummy account kept here: pretend money, real prices.</p>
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
