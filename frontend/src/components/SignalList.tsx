import type { Signal } from "../api/types";

export const sideWord = (s: Signal) => (s.side === "long" ? "Long" : "Short");
export const styleWord = (s: Signal) => (s.style === "swing" ? "Swing" : "Intraday");

export function setupName(setup: string): string {
  const words = setup.replace(/_/g, " ");
  const named = words.replace(/^orb\b/, "Opening range breakout").replace(/^vwap/, "VWAP").replace(/ (long|short)$/, "");
  return named.charAt(0).toUpperCase() + named.slice(1);
}

interface Props {
  signals: Signal[];
  selected: number | null;
  onSelect: (id: number) => void;
}

export function SignalList({ signals, selected, onSelect }: Props) {
  return (
    <ul className="signal-list plain" aria-label="Signals">
      {signals.map((s) => (
        <li key={s.id}>
          <button type="button" className="signal-row" aria-pressed={s.id === selected} onClick={() => onSelect(s.id)}>
            <span className="row">
              <span className="signal-symbol">{s.symbol}</span>
              <span className="signal-score num">{s.score}</span>
            </span>
            <span className="row">
              <span><b className={s.side === "long" ? "up" : "down"}>{sideWord(s)}</b> <span className="lbl">· {styleWord(s)}</span></span>
              {s.paper && <span className="tag">Practice</span>}
            </span>
            <span className="lbl">{setupName(s.setup)}{s.state === "open" ? "" : " · Ended"}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
