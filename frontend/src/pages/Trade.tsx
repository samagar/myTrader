import { useState } from "react";
import { usePoll } from "../api/client";
import type { LiveState, MorningView } from "../api/types";
import { Contenders } from "../components/Contenders";
import { GuardBar } from "../components/GuardBar";
import { SymbolPanel, TickerSearch } from "../components/TickerSearch";
import { TradesBooked } from "../components/TradesBooked";

export function Trade({ live }: { live: LiveState }) {
  const [symbol, setSymbol] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const morning = usePoll<MorningView>(`/api/morning?n=${nonce}`, 5_000);
  const jump = () => document.getElementById("trades-booked")?.scrollIntoView?.({ behavior: "smooth", block: "start" });

  return (
    <main className="page" id="main">
      <div className="toolbar">
        <h1>Trade</h1>
        <button type="button" className="icon-btn" onClick={jump}>Trades booked ↓</button>
        <TickerSearch onOpen={setSymbol} />
      </div>
      <GuardBar guard={live.guard} />
      <div className="stack">
        <Contenders view={morning} signals={live.signals} marketOpen={live.status?.market_open === true} onOpen={setSymbol} />
        <TradesBooked live={live} onOpen={setSymbol} />
      </div>
      {symbol && <SymbolPanel symbol={symbol} onClose={() => setSymbol(null)} onChange={() => setNonce((n) => n + 1)} />}
    </main>
  );
}
