import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { LiveState } from "../api/types";
import { portfolio, stubFetch } from "../test-fixtures";
import { TradesBooked } from "./TradesBooked";

afterEach(() => {
  vi.unstubAllGlobals();
});

const iso = (d: Date) => d.toISOString();
const now = new Date();
const longAgo = new Date(now.getTime() - 20 * 86_400_000);
const base = { side: "long", style: "day", source: "morning", setup: null, qty: 40, entry: "190.00", stop: "188.00", target: "194.00", risk_usd: "80.00", opened_at: iso(longAgo), exit_price: null, closed_at: null, r_multiple: null, price: null };
const open = { ...base, id: 1, symbol: "AAPL", state: "open", pnl: "20.00" };
const closedToday = { ...base, id: 2, symbol: "TSLA", state: "target", pnl: "80.00", r_multiple: "1.00", closed_at: iso(now) };
const closedOld = { ...base, id: 3, symbol: "AMD", state: "stop", pnl: "-80.00", r_multiple: "-1.00", closed_at: iso(longAgo) };
const paper = { start_balance: "20000", equity: "20100.00", cash: "12400.00", realized: "0", unrealized: "20.00", open: [open], closed: [closedToday, closedOld], stats: { trades: 2, win_rate: null, expectancy_r: null } };

const acct = (id: string, kind: string, name: string | null) => ({ id, kind, name, equity: "5000", day_change: null, day_pct: null, realized: null, unrealized: null });
const accounts = {
  month: "2026-11-01",
  accounts: [acct("••••2861", "regular", "Roth IRA"), acct("••••7733", "day", "Day desk")],
  day: { count: 1, equity: "5000", day_change: "120.00", day_pct: "2.40", realized: "100.00", unrealized: "20.00" },
  calendar: [],
};
const pos = (symbol: string, account: string) => ({ symbol, qty: "10", market_value: "1000", price: "100", day_pnl: "5", total_pnl: "50", accounts: [account], price_source: "alpaca" as const });
const live = { portfolio: portfolio({ positions: [pos("MSFT", "••••2861"), pos("NVDA", "••••7733")] }) } as unknown as LiveState;

const setup = (extra: Record<string, unknown> = {}) => {
  const f = stubFetch({ "/api/paper": paper, "/api/accounts": accounts, ...extra });
  vi.stubGlobal("fetch", f.fn);
  render(<TradesBooked live={live} onOpen={() => {}} />);
  return f;
};

test("defaults to the day trading account and practice, open trades, by name", async () => {
  setup();
  expect(await screen.findByText("AAPL")).toBeInTheDocument();
  expect(screen.getByText("NVDA")).toBeInTheDocument();
  expect(screen.queryByText("MSFT")).toBeNull();
  expect(screen.getAllByText(/Day desk/).length).toBeGreaterThan(1); // the chip and the row
  expect(screen.queryByText(/7733/)).toBeNull();
});

test("other accounts can be switched on", async () => {
  setup();
  await screen.findByText("AAPL");
  fireEvent.click(screen.getByRole("button", { name: "Roth IRA" }));
  expect(screen.getByText("MSFT")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Day desk/ }));
  expect(screen.queryByText("NVDA")).toBeNull();
});

test("closed trades default to today, and All brings back older ones", async () => {
  setup();
  await screen.findByText("AAPL");
  fireEvent.click(screen.getByRole("button", { name: "Closed" }));
  expect(screen.getByText("TSLA")).toBeInTheDocument();
  expect(screen.queryByText("AMD")).toBeNull();
  expect(screen.queryByText("AAPL")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "All" }));
  expect(screen.getByText("AMD")).toBeInTheDocument();
});

test("today's day trading money and percent are shown", async () => {
  setup();
  const strip = await screen.findByLabelText("Today");
  expect(await within(strip).findByText("+$120.00")).toBeInTheDocument();
  expect(within(strip).getByText("+2.40%")).toBeInTheDocument();
  expect(within(strip).getByText("+$80.00")).toBeInTheDocument(); // practice closed today
});

test("the calendar opens on the icon and marks days at 2% or more (practice base included)", async () => {
  const month = `${new Date().toISOString().slice(0, 7)}-01`;
  const day = `${month.slice(0, 8)}02`;
  const { calls } = setup({ "/api/accounts/calendar": { month, calendar: [{ day, pnl: "900.00", pct: "9.00", base: "10000" }], month_gain: "900.00" } });
  await screen.findByText("AAPL");
  fireEvent.click(screen.getByRole("button", { name: "Calendar of days" }));
  const cell = await screen.findByLabelText(new RegExp(`^${day}`));
  expect(cell).toHaveAttribute("data-kind", "great");
  expect(calls.some((c) => c.url.includes("/api/accounts/calendar?ids="))).toBe(true);
});
