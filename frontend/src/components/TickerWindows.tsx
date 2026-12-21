import { useMemo, useRef, useState } from "react";
import { usePoll } from "../api/client";
import type { AccountsView, AutopilotView, LiveState, PaperView } from "../api/types";
import { accountName } from "./AccountPicker";
import type { Levels } from "./PriceChart";
import { PositionStrip } from "./PositionStrip";
import { SymbolDetails } from "./SymbolDetails";

export interface TickerWindow { id: number; symbol: string; levels?: Levels; swing?: boolean; minimized: boolean; x: number; y: number }

export const MAX_WINDOWS = 6;

/** Floating ticker windows: each is its own copy of a stock's details, so several can sit side by side to compare.
 *  They live in the app shell, so they stay open when you change tab or pick another ticker in the main pane. */
export function TickerWindows({ windows, live, onChange, onClose }: {
  windows: TickerWindow[];
  live: LiveState;
  onChange: (next: TickerWindow[]) => void;
  onClose: (id: number) => void;
}) {
  const paper = usePoll<PaperView>("/api/paper", 15_000);
  const autopilot = usePoll<AutopilotView>("/api/autopilot", 15_000);
  const accounts = usePoll<AccountsView>("/api/accounts", 60_000);
  const names = useMemo(() => new Map((accounts?.accounts ?? []).map((a) => [a.id, accountName(a)])), [accounts]);
  const [top, setTop] = useState<number | null>(null);
  const drag = useRef<{ id: number; dx: number; dy: number } | null>(null);

  const patch = (id: number, p: Partial<TickerWindow>) => onChange(windows.map((w) => (w.id === id ? { ...w, ...p } : w)));
  const restore = (id: number) => { setTop(id); patch(id, { minimized: false }); };
  const shown = windows.filter((w) => !w.minimized);
  const tray = windows.filter((w) => w.minimized);

  const onDown = (e: React.PointerEvent, w: TickerWindow) => {
    if ((e.target as HTMLElement).closest("button")) return;
    drag.current = { id: w.id, dx: e.clientX - w.x, dy: e.clientY - w.y };
    setTop(w.id);
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  };
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const x = Math.min(Math.max(0, e.clientX - d.dx), window.innerWidth - 120);
    const y = Math.min(Math.max(0, e.clientY - d.dy), window.innerHeight - 60);
    patch(d.id, { x, y });
  };

  if (windows.length === 0) return null;
  return (
    <>
      {shown.map((w) => (
        <section key={w.id} className="tk-window card" style={{ left: w.x, top: w.y, zIndex: w.id === top ? 41 : 40 }} role="dialog" aria-label={`${w.symbol} details`} onPointerDown={() => setTop(w.id)}>
          <header className="tk-head" onPointerDown={(e) => onDown(e, w)} onPointerMove={onMove} onPointerUp={() => { drag.current = null; }}>
            <b>{w.symbol}</b>
            <span className="lbl">drag to move · drag the corner to resize</span>
            <button type="button" className="icon-btn" aria-label={`Minimize ${w.symbol}`} title="Minimize" onClick={() => patch(w.id, { minimized: true })}>–</button>
            <button type="button" className="icon-btn" aria-label={`Close ${w.symbol}`} title="Close" onClick={() => onClose(w.id)}>×</button>
          </header>
          <div className="tk-body">
            <PositionStrip symbol={w.symbol} holdings={live.portfolio?.positions ?? []} practice={paper?.open ?? []} autopilot={autopilot?.account?.open ?? []} accountNames={names} />
            <SymbolDetails symbol={w.symbol} levels={w.levels} swing={w.swing} onChange={() => {}} chatFocus={false} />
          </div>
        </section>
      ))}
      {tray.length > 0 && (
        <div className="tk-tray" role="toolbar" aria-label="Minimized tickers">
          <span className="lbl">Minimized</span>
          {tray.map((w) => (
            <span key={w.id} className="tk-chip">
              <button type="button" onClick={() => restore(w.id)} title={`Open ${w.symbol}`}>{w.symbol}</button>
              <button type="button" aria-label={`Close ${w.symbol}`} onClick={() => onClose(w.id)}>×</button>
            </span>
          ))}
        </div>
      )}
    </>
  );
}
