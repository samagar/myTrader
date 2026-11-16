import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { LongTermPicks } from "./LongTermPicks";

afterEach(() => { vi.unstubAllGlobals(); });

const plan = { status: "buy_zone", status_text: "Near its recent average.", entry_low: "98.00", entry_high: "101.00", target: "130.00", target_note: "Average of 30 analysts", upside_pct: "28.71", review_below: "81.00", downside_pct: "19.80", time: { analyst_months: 12, pace_months: 30, pace_label: "3-year", pace_pct: "10.00" } };
const pick = (symbol: string, name: string, score: number, over = {}) => ({ symbol, name, sector: "Technology", price: "100.00", score, facts: ["Profit margin 41%"], flags: [], plan, ...over });
const view = {
  as_of: "2026-11-16T22:00:00Z", screened: 100, note: "A screen on published numbers. It is not investment advice.",
  stocks: [pick("MSFT", "Microsoft", 98), pick("META", "Meta", 95, { flags: ["Trading below its 200-day average"] })],
  etfs: [pick("VOO", "Vanguard S&P 500 ETF", 86, { facts: ["Fee 0.03% a year"] })],
};

test("shows the top companies with their numbers and warnings, and switches to ETFs", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/longterm": view }).fn);
  render(<LongTermPicks />);
  expect(await screen.findByText("Microsoft")).toBeInTheDocument();
  expect(screen.getByText("98")).toBeInTheDocument();
  expect(screen.getByText(/Trading below its 200-day average/)).toBeInTheDocument();
  expect(screen.getByText(/not for day trading/)).toBeInTheDocument();
  expect(screen.getAllByText("Buy zone now").length).toBe(2);
  expect(screen.getAllByText("$98.00 to $101.00").length).toBe(2); // entry
  expect(screen.getAllByText("Average of 30 analysts").length).toBeGreaterThan(0);
  expect(screen.getAllByText("$81.00").length).toBeGreaterThan(0); // re-check level
  expect(screen.getAllByText(/about 12 months on the analysts' horizon, about 2.5 years at its own 3-year pace \(10% a year\)/).length).toBe(2);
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
