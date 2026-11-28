import type { PaperRow, PositionView } from "../api/types";
import { formatMoney } from "../lib/format";

const dollars = (v: string | number | null | undefined) => (v === null || v === undefined ? "—" : `$${Number(v).toFixed(2)}`);

function Pnl({ v, label }: { v: string | null; label?: string }) {
  if (v === null) return null;
  return <span className={`pos-pnl ${Number(v) < 0 ? "down" : Number(v) > 0 ? "up" : ""}`}>{label ? `${label} ` : ""}{formatMoney(v, { signed: true, cents: true })}</span>;
}

/** What you already have in this symbol, on one compact line each: real holdings by account, and open practice
 *  and Autopilot trades. Nothing shows when you have none. */
export function PositionStrip({ symbol, holdings, practice, autopilot, accountNames }: {
  symbol: string; holdings: PositionView[]; practice: PaperRow[]; autopilot: PaperRow[]; accountNames: Map<string, string>;
}) {
  const real = holdings.filter((h) => h.symbol === symbol).flatMap((h) => {
    const lots = h.by_account && h.by_account.length > 0 ? h.by_account : [{ account: h.accounts.join(", "), qty: h.qty, market_value: h.market_value, day_pnl: h.day_pnl, total_pnl: h.total_pnl }];
    return lots.map((l) => ({ ...l, key: `${h.symbol}:${l.account}` }));
  });
  const mine = practice.filter((r) => r.symbol === symbol);
  const auto = autopilot.filter((r) => r.symbol === symbol);
  if (real.length + mine.length + auto.length === 0) return null;
  const trade = (r: PaperRow) => (
    <>
      <b>{r.side === "long" ? "Long" : "Short"}</b>
      <span>{dollars(r.entry)} × {r.qty}</span>
      <Pnl v={r.pnl} />
      <span className="lbl">stop {dollars(r.stop)} · target {dollars(r.target)}</span>
    </>
  );
  return (
    <section className="pos-strip" aria-label="Your position">
      {real.map((l) => {
        const q = Number(l.qty);
        const each = l.market_value && q ? Math.abs(Number(l.market_value) / q) : null;
        return (
          <div key={l.key} className="pos-chip real">
            <span className="pos-tag">{accountNames.get(l.account) ?? l.account}</span>
            <b>{q < 0 ? "Short" : "Long"}</b>
            <span>{each === null ? "" : `${dollars(each)} × `}{Math.abs(q)}</span>
            <Pnl v={l.total_pnl} label="total" />
            <Pnl v={l.day_pnl} label="today" />
          </div>
        );
      })}
      {mine.map((r) => <div key={`p${r.id}`} className="pos-chip practice"><span className="pos-tag">Practice</span>{trade(r)}</div>)}
      {auto.map((r) => <div key={`a${r.id}`} className="pos-chip auto"><span className="pos-tag">Autopilot</span>{trade(r)}</div>)}
    </section>
  );
}
