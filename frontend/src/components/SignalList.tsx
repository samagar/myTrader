import type { Signal } from "../api/types";
import { formatMoney } from "../lib/format";

export const sideWord = (s: Signal) => (s.side === "long" ? "Long" : "Short");
export const styleWord = (s: Signal) => (s.style === "swing" ? "Swing" : "Intraday");

export function setupName(setup: string): string {
  const words = setup.replace(/_/g, " ");
  const named = words.replace(/^orb\b/, "Opening range breakout").replace(/^vwap/, "VWAP").replace(/ (long|short)$/, "");
  return named.charAt(0).toUpperCase() + named.slice(1);
}

const money = (v: string) => formatMoney(v, { cents: true });
const clock = (iso: string) => new Date(iso).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" });

interface Props {
  signals: Signal[];
  selected: number | null;
  onSelect: (id: number) => void;
}

/** One precise card per trade: what, where, by when, stop, target, and the one-line reason. */
export function SignalList({ signals, selected, onSelect }: Props) {
  return (
    <ul className="plain stack tight" aria-label="Signals">
      {signals.map((s) => (
        <li key={s.id}>
          <button type="button" className="trade-card" aria-pressed={s.id === selected} onClick={() => onSelect(s.id)}>
            <span className="row">
              <span className="row-gap">
                <b className="signal-symbol">{s.symbol}</b>
                <span className={`side ${s.side === "long" ? "buy" : "short"}`}>{sideWord(s)} · {styleWord(s)}</span>
              </span>
              <span className="row-gap">
                {s.paper && <span className="tag">Practice</span>}
                <span className="signal-score num" title="Score">{s.score}</span>
              </span>
            </span>
            <span className="trade-facts">
              <span><i>Where</i><b>{money(s.entry_low)}–{money(s.entry_high)}</b></span>
              <span><i>Start</i><b>{s.state === "open" ? `by ${clock(s.valid_until)}` : "Ended"}</b></span>
              <span><i>Stop</i><b className="down">{money(s.stop)}</b></span>
              <span><i>Target</i><b className="up">{money(s.target)}</b></span>
            </span>
            <span className="why">{s.reasons[0] ?? setupName(s.setup)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
