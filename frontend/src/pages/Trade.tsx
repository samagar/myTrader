import { useState } from "react";
import { usePoll } from "../api/client";
import type { LiveState, MorningView } from "../api/types";
import { Contenders } from "../components/Contenders";
import { GuardBar } from "../components/GuardBar";
import { SymbolPanel, TickerSearch } from "../components/TickerSearch";
import { TopMovers } from "../components/TopMovers";
import { TradesBooked } from "../components/TradesBooked";

export function Trade({ live }: { live: LiveState }) {
  const [symbol, setSymbol] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const morning = usePoll<MorningView>(`/api/morning?n=${nonce}`, 5_000);

  return (
    <main className="page" id="main">
      <div className="toolbar">
        <h1>Trade</h1>
        <TickerSearch onOpen={setSymbol} />
      </div>
      <GuardBar guard={live.guard} />
      <div className="trade-layout">
        <div className="trade-main stack">
          <Contenders view={morning} signals={live.signals} marketOpen={live.status?.market_open === true} onOpen={setSymbol} />
        </div>
        <aside className="trade-rail" aria-label="Top movements">
          <TopMovers inPlay={live.in_play} morning={morning} onOpen={setSymbol} />
        </aside>
      </div>
      <TradesBooked live={live} onOpen={setSymbol} />
      {symbol && <SymbolPanel symbol={symbol} onClose={() => setSymbol(null)} onChange={() => setNonce((n) => n + 1)} />}
    </main>
  );
}
