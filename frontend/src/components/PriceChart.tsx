import { useEffect, useRef, useState } from "react";
import { getJson } from "../api/client";

export interface Candle { t: number; o: string; h: string; l: string; c: string; v: number }
interface ChartView { symbol: string; span: string; candles: Candle[] }
export interface Levels { entry?: number | null; stop?: number | null; target?: number | null; entryAt?: string | null }

const SPANS = ["1D", "5D", "1M", "6M", "1Y"] as const;
type Span = (typeof SPANS)[number];

const css = (name: string, fallback: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

/** The candle a time falls in: the last one that opened at or before it. */
export function candleAt(candles: Candle[], iso: string): number | null {
  const at = Math.floor(new Date(iso).getTime() / 1000);
  let found: number | null = null;
  for (const c of candles) if (c.t <= at) found = c.t;
  return found;
}

/** Our own chart: candles and volume from our price data, with the trade's entry, stop and target drawn on it.
 *  Nothing is sent to a third party; the full TradingView chart is one link away. */
export function PriceChart({ symbol, levels, swing = false }: { symbol: string; levels?: Levels; swing?: boolean }) {
  const [span, setSpan] = useState<Span>(swing ? "1M" : "1D");
  const [view, setView] = useState<ChartView | "none" | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => { setSpan(swing ? "1M" : "1D"); }, [symbol, swing]);
  useEffect(() => {
    let live = true;
    setView(null);
    getJson<ChartView>(`/api/chart/${encodeURIComponent(symbol)}?span=${span}`).then((v) => live && setView(v.candles.length ? v : "none"), () => live && setView("none"));
    return () => { live = false; };
  }, [symbol, span]);

  const data = view && view !== "none" ? view : null;
  const entry = levels?.entry ?? null, stop = levels?.stop ?? null, target = levels?.target ?? null, entryAt = levels?.entryAt ?? null;
  useEffect(() => {
    const el = box.current;
    if (!el || !data) return;
    let chart: import("lightweight-charts").IChartApi | null = null;
    let observer: ResizeObserver | null = null;
    let cancelled = false;
    import("lightweight-charts").then((lw) => {
      if (cancelled || !box.current) return;
      try {
        chart = lw.createChart(el, {
          height: Math.round(Math.max(220, Math.min(320, window.innerHeight * 0.33))),
          layout: { background: { color: css("--card", "#fff") }, textColor: css("--muted", "#777"), fontFamily: "inherit" },
          grid: { vertLines: { color: css("--border", "#eee") }, horzLines: { color: css("--border", "#eee") } },
          rightPriceScale: { borderColor: css("--border", "#eee") },
          timeScale: { borderColor: css("--border", "#eee"), timeVisible: span === "1D" || span === "5D", secondsVisible: false },
          crosshair: { mode: 0 },
          handleScroll: { mouseWheel: false, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
          handleScale: { mouseWheel: false, pinch: true, axisPressedMouseMove: true },
        });
        const up = css("--up", "#12805a"), down = css("--down", "#c2412f");
        const series = chart.addCandlestickSeries({ upColor: up, downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down });
        series.setData(data.candles.map((c) => ({ time: c.t as never, open: Number(c.o), high: Number(c.h), low: Number(c.l), close: Number(c.c) })));
        const volume = chart.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "" });
        volume.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
        volume.setData(data.candles.map((c) => ({ time: c.t as never, value: c.v, color: Number(c.c) >= Number(c.o) ? `${up}55` : `${down}55` })));
        const line = (price: number | null, color: string, title: string) => price && series.createPriceLine({ price, color, lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title });
        line(entry, css("--muted", "#888"), "Entry");
        line(stop, down, "Stop");
        line(target, up, "Target");
        const when = entryAt ? candleAt(data.candles, entryAt) : null;
        if (when !== null && entryAt) series.setMarkers([{ time: when as never, position: "belowBar", color: css("--accent", "#5b4bdb"), shape: "arrowUp", text: "Entry" }]);
        chart.timeScale().fitContent();
        observer = new ResizeObserver(() => chart && chart.applyOptions({ width: el.clientWidth }));
        observer.observe(el);
        chart.applyOptions({ width: el.clientWidth });
      } catch {
        setFailed(true);
      }
    });
    return () => {
      cancelled = true;
      observer?.disconnect();
      chart?.remove();
    };
  }, [data, entry, stop, target, entryAt, span]);

  return (
    <div className="cd-chart">
      <div className="chart-bar">
        <div className="tr-chips" role="group" aria-label="Chart range">
          {SPANS.map((s) => <button key={s} type="button" className="chip-button" aria-pressed={span === s} onClick={() => setSpan(s)}>{s}</button>)}
        </div>
        <a className="btn-link" href={`https://www.tradingview.com/chart/?symbol=${encodeURIComponent(symbol)}`} target="_blank" rel="noopener noreferrer">Open in TradingView ↗</a>
      </div>
      {view === null && <p className="lbl chart-msg">Loading the chart…</p>}
      {view === "none" && <p className="lbl chart-msg">No price data for this range right now.</p>}
      {failed && <p className="lbl chart-msg">The chart could not be drawn here.</p>}
      <div ref={box} className="chart-box" aria-label={`${symbol} candle chart`} />
    </div>
  );
}
