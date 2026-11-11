import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { LiveState } from "../api/types";
import { portfolio, stubFetch } from "../test-fixtures";
import { TradesBooked } from "./TradesBooked";

afterEach(() => {
  vi.unstubAllGlobals();
});

const row = { id: 1, symbol: "AAPL", side: "long", style: "day", source: "morning", setup: null, qty: 40, entry: "190.00", stop: "188.00", target: "194.00", risk_usd: "80.00", opened_at: "2026-11-09T15:00:00Z", state: "open", exit_price: null, closed_at: null, pnl: "20.00", r_multiple: null, price: "190.50" };
const paper = { start_balance: "20000", equity: "20020.00", cash: "12400.00", realized: "0", unrealized: "20.00", open: [row], closed: [], stats: { trades: 0, win_rate: null, expectancy_r: null } };
const acct = (id: string, kind: string) => ({ id, kind, equity: "5000", day_change: null, day_pct: null, realized: null, unrealized: null });
const accounts = { month: "2026-11-01", accounts: [acct("…2861", "regular"), acct("…7733", "practice")], calendar: [] };
const pos = (symbol: string, account: string) => ({ symbol, qty: "10", market_value: "1000", price: "100", day_pnl: "5", total_pnl: "50", accounts: [account], price_source: "alpaca" as const });
const live = { portfolio: portfolio({ positions: [pos("MSFT", "…2861"), pos("NVDA", "…7733")] }) } as unknown as LiveState;

test("lists real and practice trades, and filters them", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/paper": paper, "/api/accounts": accounts }).fn);
  render(<TradesBooked live={live} onOpen={() => {}} />);
  expect(await screen.findByText("AAPL")).toBeInTheDocument();
  expect(screen.getByText("MSFT")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Real" }));
  expect(screen.getByText("MSFT")).toBeInTheDocument();
  expect(screen.queryByText("AAPL")).toBeNull();
  expect(screen.queryByText("NVDA")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Practice" }));
  expect(screen.getByText("NVDA")).toBeInTheDocument();
  expect(screen.getByText("AAPL")).toBeInTheDocument();
  expect(screen.queryByText("MSFT")).toBeNull();
});

test("a Robinhood account marked Practice supplies the practice balance", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/paper": paper, "/api/accounts": accounts }).fn);
  render(<TradesBooked live={live} onOpen={() => {}} />);
  expect(await screen.findByText("Practice account balance")).toBeInTheDocument();
});
