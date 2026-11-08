import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import type { Guard, Signal } from "../api/types";
import { live, stubFetch } from "../test-fixtures";
import { Trade } from "./Trade";

const signal = (over: Partial<Signal> = {}): Signal => ({
  id: 1, day: "2026-11-05", symbol: "NVDA", setup: "orb_long", style: "intraday", side: "long",
  entry_low: "142.10", entry_high: "142.60", stop: "141.40", target: "145.452", reward_risk: "2.37",
  shares: 211, risk_usd: "253.2", valid_until: "2026-11-05T15:15:00+00:00", invalidate_price: "143.85",
  warnings: ["Confirm it's tradable in Robinhood"], reasons: ["Closed above the range"], score: 86,
  checklist: [{ ok: true, text: "Closed above the range" }], created_at: "2026-11-05T15:00:00+00:00",
  state: "open", touched_at: null, last_price: null, resolved_at: null, exit_price: null,
  r_multiple: null, paper: true, action: null, opinion_verdict: "agree", opinion_text: "Clean break.",
  ...over,
});

const short = () => signal({
  id: 2, symbol: "RIVN", side: "short", setup: "vwap_loss_short", score: 74, opinion_verdict: null, opinion_text: null,
  warnings: ["Confirm it's tradable in Robinhood", "Confirm you can borrow before entering"],
});
const swing = () => signal({ id: 3, symbol: "AMD", style: "swing", setup: "base_breakout_long", score: 81 });

const guard = (over: Partial<Guard> = {}): Guard => ({
  state: "open", reasons: [], trades_today: 2, max_trades: 5, loss_used_usd: "0", loss_limit_usd: "500",
  streak_losses: 0, time_warning: null, ...over,
});

const stats = { trades: 30, win_rate: "0.54", avg_win_r: "2", avg_loss_r: "-1", expectancy_r: "0.4", max_drawdown_r: "3" };
const record = {
  engine: stats, you: { ...stats, win_rate: "0.58" }, sonnet_agreed: stats, sonnet_disagreed: stats, paused: [],
  setups: { orb_long: { live: true, backtest: stats, recent: stats } },
};
const bar = (i: number) => ({ symbol: "NVDA", ts: `2026-11-05T15:0${i}:00+00:00`, open: "142", high: "143", low: "141", close: "142.5", volume: 10 });

let calls: ReturnType<typeof stubFetch>;
beforeEach(() => {
  calls = stubFetch({
    "/api/record": record,
    "/api/signals/1/bars": [bar(1), bar(2)],
    "/api/signals/2/bars": [],
    "/api/signals/3/bars": [],
    "/api/signals/1/action": signal({ action: "taken" }),
    "/api/signals/2/opinion": { opinion: { verdict: "caution", reasoning: "Thin." } },
  });
  vi.stubGlobal("fetch", calls.fn);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const view = (signals: Signal[], g: Guard = guard()) => {
  const out = render(<Trade live={live({ signals, guard: g, in_play: [{ symbol: "SMCI", change_pct: "5.2", rvol: "4.2" }] })} />);
  fireEvent.click(screen.getByRole("tab", { name: /Trade now/ }));
  return out;
};

describe("signals", () => {
  test("long and short are named in words", () => {
    view([signal(), short()]);
    expect(screen.getAllByText("Long").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Short").length).toBeGreaterThan(0);
  });

  test("highest score is selected first", () => {
    view([short(), signal()]);
    expect(screen.getByRole("heading", { level: 2, name: /NVDA/ })).toBeInTheDocument();
  });

  test("detail shows the risk plan", () => {
    view([signal()]);
    const plan = screen.getByRole("group", { name: "Risk plan" });
    expect(plan).toHaveTextContent("$142.10–$142.60");
    expect(plan).toHaveTextContent("$141.40");
    expect(plan).toHaveTextContent("211 shares");
    expect(plan).toHaveTextContent("2.4 : 1");
  });

  test("short shows the confirm-borrow warning", () => {
    view([short()]);
    expect(screen.getByText("Confirm you can borrow before entering")).toBeInTheDocument();
  });

  test("practice label while paper mode is on", () => {
    view([signal()]);
    expect(screen.getAllByText("Practice").length).toBeGreaterThan(0);
  });

  test("no practice label on a real signal", () => {
    view([signal({ paper: false })]);
    expect(screen.queryByText("Practice")).not.toBeInTheDocument();
  });

  test("expired signal has no action buttons", () => {
    view([signal({ state: "expired" })]);
    expect(screen.queryByRole("button", { name: "I took it" })).not.toBeInTheDocument();
    expect(screen.getByText(/Expired/)).toBeInTheDocument();
  });

  test("I took it records the action", async () => {
    view([signal()]);
    fireEvent.click(screen.getByRole("button", { name: "I took it" }));
    await waitFor(() => expect(calls.calls.some((c) => c.url === "/api/signals/1/action")).toBe(true));
  });

  test("Sonnet's view shows when there is one", () => {
    view([signal()]);
    expect(screen.getByText("Clean break.")).toBeInTheDocument();
  });

  test("Quick verdict appears when there is no opinion", () => {
    view([short()]);
    expect(screen.getByRole("button", { name: "Quick verdict" })).toBeInTheDocument();
  });

  test("says the live signal does not use news", () => {
    view([signal()]);
    expect(screen.getByText(/does not use news/)).toBeInTheDocument();
  });
});

describe("filters", () => {
  test("filter by style and side", () => {
    view([signal(), short(), swing()]);
    fireEvent.click(screen.getByRole("button", { name: "Swing" }));
    const list = screen.getByRole("list", { name: "Signals" });
    expect(within(list).getByText("AMD")).toBeInTheDocument();
    expect(within(list).queryByText("NVDA")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Short" }));
    expect(within(list).getByText("RIVN")).toBeInTheDocument();
  });
});

describe("guard", () => {
  test("paused guard explains why no new signals appear", () => {
    view([], guard({ state: "paused", reasons: ["Daily loss limit reached"] }));
    expect(screen.getByText("Daily loss limit reached")).toBeInTheDocument();
    expect(screen.getByText(/No new signals/)).toBeInTheDocument();
  });

  test("unknown guard shows a note, not open", () => {
    view([], guard({ state: "unknown", reasons: ["Day P&L is unknown, so the loss limit can't be checked"] }));
    expect(screen.getByText(/can't be checked/)).toBeInTheDocument();
    expect(screen.queryByText("Open for signals")).not.toBeInTheDocument();
  });

  test("shows trades against the limit", () => {
    view([]);
    expect(screen.getByText("2 of 5")).toBeInTheDocument();
  });
});

describe("empty and side panels", () => {
  test("empty state explains only tested setups are shown", async () => {
    view([]);
    expect(await screen.findByText(/passed testing/)).toBeInTheDocument();
  });

  test("in play list shows change and volume", () => {
    view([]);
    const panel = screen.getByRole("region", { name: "In play" });
    expect(panel).toHaveTextContent("SMCI");
    expect(panel).toHaveTextContent("+5.20%");
    expect(panel).toHaveTextContent("4.2×");
  });

  test("record compares the engine and you", async () => {
    view([]);
    const panel = await screen.findByRole("region", { name: "Track record" });
    await waitFor(() => expect(panel).toHaveTextContent("54%"));
    expect(panel).toHaveTextContent("58%");
  });
});
