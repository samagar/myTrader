import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Practice } from "../pages/Practice";
import { stubFetch } from "../test-fixtures";
import { PracticeButton } from "./PracticeButton";

afterEach(() => {
  vi.unstubAllGlobals();
});

const row = { id: 1, symbol: "AAPL", side: "long", style: "day", source: "morning", setup: null, qty: 40, entry: "190.00", stop: "188.00", target: "194.00", risk_usd: "80.00", opened_at: "2026-11-09T15:00:00Z", state: "open", exit_price: null, closed_at: null, pnl: "20.00", r_multiple: null, price: "190.50" };
const view = { start_balance: "20000", equity: "20020.00", cash: "12400.00", realized: "0", unrealized: "20.00", open: [row], closed: [], stats: { trades: 0, win_rate: null, expectancy_r: null } };

test("the Practice tab shows the pretend account and its open trade", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/paper": view }).fn);
  render(<Practice />);
  expect(await screen.findByText("AAPL")).toBeInTheDocument();
  expect(screen.getByText("$20,020.00")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Close now" })).toBeInTheDocument();
});

test("Practice this sends the plan and reports the fill", async () => {
  const { fn, calls } = stubFetch({ "/api/paper/trade": view });
  vi.stubGlobal("fetch", fn);
  render(<PracticeButton symbol="AAPL" side="long" style="day" stop="188.00" target="194.00" source="morning" />);
  fireEvent.click(screen.getByRole("button", { name: "Practice this" }));
  expect(await screen.findByText(/Filled 40 shares at \$190.00/)).toBeInTheDocument();
  expect(JSON.parse(String(calls[0].init?.body))).toMatchObject({ symbol: "AAPL", side: "long", stop: "188.00", source: "morning" });
});

test("a refusal from the server is shown, not swallowed", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/paper/trade": () => new Response(JSON.stringify({ detail: "The price is already past the plan's stop." }), { status: 422, headers: { "content-type": "application/json" } }) }).fn);
  render(<PracticeButton symbol="AAPL" side="long" style="day" stop="188.00" target="194.00" source="morning" />);
  fireEvent.click(screen.getByRole("button", { name: "Practice this" }));
  expect(await screen.findByText(/already past/)).toBeInTheDocument();
});
