import { useState } from "react";
import type { LiveState } from "../api/types";
import { SymbolPanel } from "../components/TickerSearch";
import { TradesBooked } from "../components/TradesBooked";

export function Booked({ live }: { live: LiveState }) {
  const [symbol, setSymbol] = useState<string | null>(null);
  return (
    <main className="page" id="main">
      <h1>Booked trades</h1>
      <TradesBooked live={live} onOpen={setSymbol} />
      {symbol && <SymbolPanel symbol={symbol} onClose={() => setSymbol(null)} onChange={() => {}} />}
    </main>
  );
}
