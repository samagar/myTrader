import type { AccountGroup } from "../api/types";
import { DASH, formatMoney, formatPct, signOf } from "../lib/format";

const tone = (v: string | null) => (signOf(v) === 1 ? "up" : signOf(v) === -1 ? "down" : "");

export function GroupCard({ title, g, id }: { title: string; g: AccountGroup | null; id: string }) {
  const empty = !g || g.count === 0;
  return (
    <section className="card group-card" aria-label={title} data-testid={id}>
      <span className="lbl">{title}{g && g.count > 0 ? ` · ${g.count} ${g.count === 1 ? "account" : "accounts"}` : ""}</span>
      <b className="big num">{empty ? DASH : formatMoney(g!.equity)}</b>
      {empty ? (
        <span className="lbl">{id === "grp-day" ? "No account is marked Day trading. Set that in Settings." : "Waiting for the first sync"}</span>
      ) : (
        <>
          <span className={`pnl ${tone(g!.day_change)}`}>
            {g!.day_change == null ? `Today ${DASH}` : `${formatMoney(g!.day_change, { signed: true, cents: true })} (${formatPct(g!.day_pct, { signed: true })}) today`}
          </span>
          <span className="lbl">
            Realized {g!.realized == null ? DASH : formatMoney(g!.realized, { signed: true, cents: true })} · Unrealized {g!.unrealized == null ? DASH : formatMoney(g!.unrealized, { signed: true, cents: true })}
          </span>
        </>
      )}
    </section>
  );
}
