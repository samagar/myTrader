import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { LongTermPicks } from "./LongTermPicks";

afterEach(() => { vi.unstubAllGlobals(); });

const plan = {
  status: "buy_zone", status_text: "Near its recent average.", entry_low: "98.00", entry_high: "101.00", target: "130.00", target_note: "Average of 30 analysts",
  upside_pct: "28.71", review_below: "81.00", downside_pct: "19.80",
  time: { analyst_months: 12, pace_months: 30, pace_label: "3-year", pace_pct: "10.00" },
};
const pick = (symbol: string, name: string, score: number, over = {}) => ({
  symbol, name, sector: "Technology", price: "100.00", score, plan,
  facts: ["Profit margin 41%", "Return on equity 34%", "Revenue growth +19%", "Earnings growth +32%", "Debt to equity 0.28", "Forward P/E 21.4", "Beta 1.04"],
  flags: ["Trading below its 200-day average", "Priced for growth"], ...over,
});
const view = {
  as_of: "2026-11-16T22:00:00Z", screened: 100, note: "A screen, not investment advice.",
  stocks: [pick("MSFT", "Microsoft", 98), pick("META", "Meta", 95)],
  etfs: [pick("VOO", "Vanguard S&P 500 ETF", 86, { facts: ["Fee 0.03% a year", "Assets $1736B", "5-year average return 11.6%", "Yield 1.1%"], flags: [] })],
};

test("shows each pick briefly: a few facts, status, entry, target, time and re-check level", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/longterm": view }).fn);
  render(<LongTermPicks />);
  expect(await screen.findByText("Microsoft")).toBeInTheDocument();
  expect(screen.getByText(/not day trading/)).toBeInTheDocument();
  expect(screen.getAllByText("Profit margin 41%").length).toBe(2);
  expect(screen.queryByText("Beta 1.04")).toBeNull(); // only the key numbers are shown
  expect(screen.queryByText("Return on equity 34%")).toBeNull();
  expect(screen.getAllByText("Buy zone now").length).toBe(2);
  expect(screen.getAllByText("$98.00 to $101.00").length).toBe(2);
  expect(screen.getAllByText("12 months to 2.5 years").length).toBe(2); // one short range, detail in the tooltip
  expect(screen.getAllByText("$81.00").length).toBeGreaterThan(0);
  expect(screen.getAllByText(/Trading below its 200-day average/).length).toBe(2);
  expect(screen.queryByText("Priced for growth")).toBeNull(); // one warning per card
});

test("switches to ETFs and shows the fund's own numbers", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/longterm": view }).fn);
  render(<LongTermPicks />);
  await screen.findByText("Microsoft");
  fireEvent.click(screen.getByRole("button", { name: "ETFs" }));
  expect(screen.getByText("Vanguard S&P 500 ETF")).toBeInTheDocument();
  expect(screen.getByText("Fee 0.03% a year")).toBeInTheDocument();
  expect(screen.queryByText("Microsoft")).toBeNull();
});

test("says so quietly when the screen cannot load", async () => {
  vi.stubGlobal("fetch", stubFetch({}).fn);
  render(<LongTermPicks />);
  expect(await screen.findByText(/could not load right now/)).toBeInTheDocument();
});
