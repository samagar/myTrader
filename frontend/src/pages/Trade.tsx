import { useState } from "react";
import { usePoll } from "../api/client";
import type { LiveState, MorningView, Signal } from "../api/types";
import { GuardBar } from "../components/GuardBar";
import { InPlay } from "../components/InPlay";
import { MorningList } from "../components/MorningList";
import { WatchlistCard } from "../components/Rail";
import { SignalDetail } from "../components/SignalDetail";
import { SignalList } from "../components/SignalList";
import { SymbolPanel, TickerSearch } from "../components/TickerSearch";
import { TrackRecord } from "../components/TrackRecord";

const FILTERS = ["All", "Intraday", "Swing", "Long", "Short"] as const;
type Filter = (typeof FILTERS)[number];

function matches(s: Signal, f: Filter): boolean {
  if (f === "All") return true;
  return f === "Intraday" || f === "Swing" ? s.style === f.toLowerCase() : s.side === f.toLowerCase();
}

/** Best first, with open signals ahead of ended ones. */
function ranked(signals: Signal[]): Signal[] {
  return [...signals].sort((a, b) => Number(b.state === "open") - Number(a.state === "open") || b.score - a.score);
}

function TradeNow({ live }: { live: LiveState }) {
  const [filter, setFilter] = useState<Filter>("All");
  const [picked, setPicked] = useState<number | null>(null);
  const shown = ranked((live.signals ?? []).filter((s) => matches(s, filter)));
  const selected = shown.find((s) => s.id === picked) ?? shown[0] ?? null;
  return (
    <div className="stack">
      <p className="lbl sub">
        {live.status?.market_open ? "Live signals from the market right now." : "The market is closed. Live trades appear here when it opens."}
      </p>
      <GuardBar guard={live.guard} />
      <div className="filters" role="group" aria-label="Filter signals">
        {FILTERS.map((f) => (
          <button key={f} type="button" className="chip-button" aria-pressed={f === filter} onClick={() => setFilter(f)}>{f}</button>
        ))}
      </div>
      {shown.length === 0 ? (
        <p className="card lbl">No live trades right now. Only setups that passed testing are shown, plus one Practice rule: opening range longs on stocks that gapped 3% or more, scoring 80 or above. Use the morning list for ideas.</p>
      ) : (
        <div className="master-detail">
          <SignalList signals={shown} selected={selected?.id ?? null} onSelect={setPicked} />
          {selected ? <SignalDetail key={selected.id} signal={selected} /> : <div />}
        </div>
      )}
      <TrackRecord />
    </div>
  );
}

export function Trade({ live }: { live: LiveState }) {
  const [tab, setTab] = useState<"morning" | "now">("morning");
  const [symbol, setSymbol] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const morning = usePoll<MorningView>(`/api/morning?n=${nonce}`, 5_000);
  const open = (live.signals ?? []).filter((s) => s.state === "open").length;

  return (
    <main className="page" id="main">
      <div className="toolbar">
        <h1>Trade</h1>
        <div className="pills" role="tablist" aria-label="Trade views">
          <button type="button" role="tab" className="pill-tab" aria-selected={tab === "morning"} onClick={() => setTab("morning")}>
            Morning list{morning?.picks.length ? <span className="count">{morning.picks.length}</span> : null}
          </button>
          <button type="button" role="tab" className="pill-tab" aria-selected={tab === "now"} onClick={() => setTab("now")}>
            Trade now{open > 0 ? <span className="count">{open}</span> : null}
          </button>
        </div>
        <TickerSearch onOpen={setSymbol} />
      </div>
      <div className="trade-layout">
        <div className="trade-main">
          {tab === "morning" ? <MorningList view={morning} onOpen={setSymbol} /> : <TradeNow live={live} />}
        </div>
        <aside className="trade-rail" aria-label="Watchlist and in play">
          <WatchlistCard
            entries={morning?.watchlist ?? []}
            missing={morning?.no_data ?? []}
            onOpen={setSymbol}
            onChange={() => setNonce((n) => n + 1)}
          />
          <InPlay rows={live.in_play} />
        </aside>
      </div>
      {symbol && <SymbolPanel symbol={symbol} onClose={() => setSymbol(null)} onChange={() => setNonce((n) => n + 1)} />}
    </main>
  );
}
