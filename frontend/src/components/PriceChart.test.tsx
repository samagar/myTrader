import { render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { PriceChart, candleAt, type Candle } from "./PriceChart";

afterEach(() => { vi.unstubAllGlobals(); });

const candle = (t: number): Candle => ({ t, o: "1", h: "2", l: "1", c: "2", v: 10 });

test("an entry time maps to the candle it fell in, and to none before the chart starts", () => {
  const cs = [candle(1000), candle(1300), candle(1600)];
  expect(candleAt(cs, new Date(1450 * 1000).toISOString())).toBe(1300);
  expect(candleAt(cs, new Date(1600 * 1000).toISOString())).toBe(1600);
  expect(candleAt(cs, new Date(500 * 1000).toISOString())).toBeNull();
});

test("a day trade opens on the one-day range and a swing on one month, with a link to TradingView", async () => {
  const f = stubFetch({ "/api/chart/AAA": { symbol: "AAA", span: "1D", candles: [] } });
  vi.stubGlobal("fetch", f.fn);
  const { rerender } = render(<PriceChart symbol="AAA" />);
  expect(await screen.findByText("No price data for this range right now.")).toBeInTheDocument();
  expect(f.calls[0].url).toBe("/api/chart/AAA?span=1D");
  expect(screen.getByRole("button", { name: "1D" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("link", { name: /TradingView/ })).toHaveAttribute("href", "https://www.tradingview.com/chart/?symbol=AAA");
  rerender(<PriceChart symbol="BBB" swing />);
  expect(await screen.findByRole("button", { name: "1M" })).toHaveAttribute("aria-pressed", "true");
});
