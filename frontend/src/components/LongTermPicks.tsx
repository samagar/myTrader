import { useEffect, useState } from "react";
import { getJson } from "../api/client";
import type { LongTermPick, LongTermView } from "../api/types";

type Kind = "stocks" | "etfs";

function Pick({ p, rank }: { p: LongTermPick; rank: number }) {
  return (
    <li className="lt-card">
      <div className="lt-head">
        <span className="lt-rank" aria-hidden="true">{rank}</span>
        <div>
          <b>{p.symbol}</b> <span className="lbl">{p.name}</span>
          <div className="lbl">{p.sector} · ${Number(p.price).toFixed(2)}</div>
        </div>
        <span className="lt-score" title="Out of 100, from the rules listed below">{p.score}</span>
      </div>
      <ul className="lt-facts plain">{p.facts.map((f) => <li key={f}>{f}</li>)}</ul>
      {p.flags.length > 0 && <ul className="lt-flags plain">{p.flags.map((f) => <li key={f}>⚠ {f}</li>)}</ul>}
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
      <p className="lbl">For investing and holding, not for day trading. Big, established companies and low-cost funds ranked on profit, growth, debt and price. A screen, not advice.</p>
      <div className="filters" role="group" aria-label="Kind of pick">
        <button type="button" className="chip-button" aria-pressed={kind === "stocks"} onClick={() => setKind("stocks")}>Companies</button>
        <button type="button" className="chip-button" aria-pressed={kind === "etfs"} onClick={() => setKind("etfs")}>ETFs</button>
      </div>
      {!view && !failed && <p className="lbl">Screening about 100 names… this takes a few seconds.</p>}
      {failed && !view && <p className="lbl">The screen could not load right now. It will try again.</p>}
      {view && (
        <>
          <ol className="lt-list plain">{view[kind].map((p, i) => <Pick key={p.symbol} p={p} rank={i + 1} />)}</ol>
          <details className="lt-how">
            <summary>How these are scored</summary>
            <p className="lbl">
              {kind === "stocks"
                ? "Companies (100 points): profit margin 20, debt 15, valuation 15 (forward P/E 20 is full marks, 40 is none), return on equity 15, revenue growth 10, positive free cash flow 10, steadiness 10 (beta near 1 or below), earnings growth 5. At most two from one sector."
                : "Funds (100 points): low fee 30 (0.05% is full marks), five-year average return 30, size 20, valuation of the holdings 10, trading above the 200-day average 10. At most two from one category."}
              {" "}{view.screened} names were screened from Yahoo Finance. {view.note}
            </p>
          </details>
        </>
      )}
    </section>
  );
}
