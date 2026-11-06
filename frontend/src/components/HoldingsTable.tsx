import type { PositionView } from "../api/types";
import { formatMoney, formatQty, isNegative, magnitude, signOf } from "../lib/format";

function bySize(a: PositionView, b: PositionView): number {
  const x = a.price_source === "none" ? null : magnitude(a.market_value);
  const y = b.price_source === "none" ? null : magnitude(b.market_value);
  if (x == null && y == null) return a.symbol.localeCompare(b.symbol);
  if (x == null) return 1;
  if (y == null) return -1;
  return y - x || a.symbol.localeCompare(b.symbol);
}

function Pnl({ value }: { value: string | null }) {
  const sign = signOf(value);
  return (
    <span className={sign === 1 ? "up" : sign === -1 ? "down" : undefined}>
      {formatMoney(value, { signed: true, cents: true })}
    </span>
  );
}

export function HoldingsTable({ positions }: { positions: PositionView[] }) {
  const rows = [...positions].sort(bySize);
  return (
    <div className="table-scroll" role="region" aria-label="Holdings table" tabIndex={0}>
      <table className="holdings" aria-label="Holdings">
        <thead>
          <tr>
            <th scope="col">Symbol</th>
            <th scope="col" className="r">Qty</th>
            <th scope="col" className="r">Price</th>
            <th scope="col" className="r">Value</th>
            <th scope="col" className="r">Today</th>
            <th scope="col" className="r">Total</th>
            <th scope="col">Account</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => {
            const priced = p.price_source !== "none";
            return (
              <tr key={`${p.symbol}-${p.accounts.join()}`}>
                <td>
                  <strong>{p.symbol}</strong>
                  {isNegative(p.qty) && <span className="tag">Short</span>}
                </td>
                <td className="r">{formatQty(p.qty)}</td>
                <td className="r">
                  {priced ? formatMoney(p.price, { cents: true }) : "—"}
                  {p.price_source === "broker" && <span className="sub">Broker price</span>}
                </td>
                <td className="r">{priced ? formatMoney(p.market_value) : "—"}</td>
                <td className="r"><Pnl value={p.day_pnl} /></td>
                <td className="r"><Pnl value={p.total_pnl} /></td>
                <td className="muted">{p.accounts.length ? p.accounts.join(", ") : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
