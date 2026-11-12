import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { PracticeButton } from "./PracticeButton";

afterEach(() => {
  vi.unstubAllGlobals();
});

const row = { id: 1, symbol: "AAPL", side: "long", style: "day", source: "morning", setup: null, qty: 40, entry: "190.00", stop: "188.00", target: "194.00", risk_usd: "80.00", opened_at: "2026-11-09T15:00:00Z", state: "open", exit_price: null, closed_at: null, pnl: "20.00", r_multiple: null, price: "190.50" };
const view = { start_balance: "20000", equity: "20020.00", cash: "12400.00", realized: "0", unrealized: "20.00", open: [row], closed: [], stats: { trades: 0, win_rate: null, expectancy_r: null } };

test("Practice this sends the plan and reports the fill", async () => {
  const { fn, calls } = stubFetch({ "/api/paper/trade": view });
  vi.stubGlobal("fetch", fn);
  render(<PracticeButton symbol="AAPL" side="long" style="day" stop="188.00" target="194.00" source="morning" />);
  fireEvent.click(screen.getByRole("button", { name: "Practice this" }));
  expect(await screen.findByText(/Filled 40 shares at \$190.00/)).toBeInTheDocument();
  const post = calls.find((c) => c.init?.method === "POST");
  expect(JSON.parse(String(post?.init?.body))).toMatchObject({ symbol: "AAPL", side: "long", stop: "188.00", source: "morning", again: false });
});

test("a refusal from the server is shown, not swallowed", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/paper/trade": () => new Response(JSON.stringify({ detail: "The price is already past the plan's stop." }), { status: 422, headers: { "content-type": "application/json" } }) }).fn);
  render(<PracticeButton symbol="AAPL" side="long" style="day" stop="188.00" target="194.00" source="morning" />);
  fireEvent.click(screen.getByRole("button", { name: "Practice this" }));
  expect(await screen.findByText(/already past/)).toBeInTheDocument();
});

test("a stock already in practice says so and the button adds a separate trade", async () => {
  const { fn, calls } = stubFetch({ "/api/paper": view, "/api/paper/trade": view });
  vi.stubGlobal("fetch", fn);
  render(<PracticeButton compact symbol="AAPL" side="long" style="day" stop="188.00" target="194.00" source="search" />);
  expect(await screen.findByText(/In practice already/)).toBeInTheDocument();
  expect(screen.getByText(/40 long at \$190.00, stop \$188.00, target \$194.00 \(\+\$20.00\)/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Add another" }));
  await screen.findByText(/Filled/);
  const post = calls.find((c) => c.init?.method === "POST");
  expect(JSON.parse(String(post?.init?.body))).toMatchObject({ again: true });
});

test("another stock is not marked as practiced", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/paper": view }).fn);
  render(<PracticeButton compact symbol="MSFT" side="long" style="day" stop="1" target="3" source="search" />);
  expect(await screen.findByRole("button", { name: "Practice" })).toBeInTheDocument();
  expect(screen.queryByText(/In practice already/)).toBeNull();
});
