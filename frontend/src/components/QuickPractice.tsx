import { useEffect, useState } from "react";
import { getJson } from "../api/client";
import type { SymbolView } from "../api/types";
import { PracticeButton } from "./PracticeButton";

/** A practice order for a stock with no ready plan (a mover, a searched ticker): choose Buy or Short and the
 *  stop and target are set from the live price and the stock's typical daily move (stop 1.5 moves away, target twice that risk). */
export function QuickPractice({ symbol }: { symbol: string }) {
  const [side, setSide] = useState<"long" | "short">("long");
  const [view, setView] = useState<SymbolView | null | "missing">(null);
  useEffect(() => {
    let live = true;
    setView(null);
    getJson<SymbolView>(`/api/symbol/${encodeURIComponent(symbol)}`).then((v) => live && setView(v), () => live && setView("missing"));
    return () => { live = false; };
  }, [symbol]);
  if (view === null) return <p className="lbl">Loading…</p>;
  const price = view !== "missing" ? Number(view.info.price) : NaN;
  const atr = view !== "missing" && view.technicals ? Number(view.technicals.atr_pct) / 100 : NaN;
  if (!Number.isFinite(price) || !Number.isFinite(atr) || atr <= 0) return <p className="lbl">No price or daily range for this one yet, so no practice order.</p>;
  const sign = side === "long" ? 1 : -1;
  const risk = price * atr * 1.5;
  const stop = (price - sign * risk).toFixed(2);
  const target = (price + sign * 2 * risk).toFixed(2);
  return (
    <div className="quick-practice">
      <div className="tr-chips" role="group" aria-label="Direction">
        <button type="button" className="chip-button" aria-pressed={side === "long"} onClick={() => setSide("long")}>Buy</button>
        <button type="button" className="chip-button" aria-pressed={side === "short"} onClick={() => setSide("short")}>Short</button>
        <span className="lbl">Swing · stop ${stop} · target ${target}</span>
      </div>
      <PracticeButton key={`${symbol}${side}`} symbol={symbol} side={side} style="swing" stop={stop} target={target} source="search" askShares={{ entry: price }} />
    </div>
  );
}
