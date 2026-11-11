import { expect, test } from "vitest";
import type { MarketRow } from "../api/types";
import { marketTrend } from "./trend";

const row = (symbol: string, change_pct: string | null): MarketRow => ({ symbol, name: symbol, price: "100", change_pct });

test("a broad rally with tech ahead and fear easing reads as two sentences", () => {
  const t = marketTrend([row("SPY", "0.9"), row("QQQ", "1.3"), row("DIA", "0.6"), row("IWM", "0.4"), row("VIXY", "-4")]);
  expect(t?.tone).toBe("up");
  expect(t?.text).toBe("Stocks are rallying strongly, with the S&P 500 up 0.90% and the Nasdaq up 1.30%. Tech is leading the Dow, small caps are lagging and fear is easing.");
});

test("a small move is called flat, and a drop is a sell-off", () => {
  expect(marketTrend([row("SPY", "0.05"), row("QQQ", "-0.1"), row("DIA", "0.1")])?.text).toBe("Stocks are flat and choppy, with the S&P 500 up 0.05% and the Nasdaq down 0.10%. No clear direction yet.");
  expect(marketTrend([row("SPY", "-1.2"), row("QQQ", "-1.6"), row("DIA", "-0.9")])?.tone).toBe("down");
});

test("no usable index numbers gives no line", () => {
  expect(marketTrend([row("SPY", null)])).toBeNull();
});
