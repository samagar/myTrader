import { useState } from "react";
import { usePoll } from "../api/client";
import type { LiveState, MorningView } from "../api/types";
import { Contenders } from "../components/Contenders";
import { LongTermPicks } from "../components/LongTermPicks";
import { MarketPulse } from "../components/MarketPulse";
import { SymbolPanel, TickerSearch } from "../components/TickerSearch";

export function Trade({ live }: { live: LiveState }) {
  const [symbol, setSymbol] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const morning = usePoll<MorningView>(`/api/morning?n=${nonce}`, 5_000);

  return (
    <main className="page" id="main">
      <div className="toolbar">
        <h1>Play Trade</h1>
        <MarketPulse />
        <TickerSearch onOpen={setSymbol} />
      </div>
      <div className="stack">
        <Contenders view={morning} signals={live.signals} marketOpen={live.status?.market_open === true} onOpen={setSymbol} />
      </div>
      <LongTermPicks />
      {symbol && <SymbolPanel symbol={symbol} onClose={() => setSymbol(null)} onChange={() => setNonce((n) => n + 1)} />}
    </main>
  );
}
