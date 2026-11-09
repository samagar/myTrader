import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { LiveCheck, PlanTiles } from "./LiveCheck";

afterEach(() => {
  vi.unstubAllGlobals();
});

test("the button runs the live check and lists each rule with its status", async () => {
  const { fn, calls } = stubFetch({
    "/api/symbol/AAPL/live": {
      state: "ok", price: "190.10", vwap: "189.50", rvol: "1.8", gap_pct: "3.2",
      range_high: "190.00", range_low: "188.00", verdict: "No day-trade rule is met right now. Nothing to act on.",
      caution: "None of the day-trade rules has passed its backtest.",
      rules: [{ setup: "orb_long", side: "long", status: "fired_earlier", allowed: false, plan: null }],
    },
  });
  vi.stubGlobal("fetch", fn);
  render(<LiveCheck symbol="AAPL" />);
  fireEvent.click(screen.getByRole("button", { name: "Run live check" }));
  expect(await screen.findByText(/Nothing to act on/)).toBeInTheDocument();
  expect(screen.getByText("Fired earlier")).toBeInTheDocument();
  expect(screen.getByText(/ignored by Trade now/)).toBeInTheDocument();
  expect(calls[0].url).toBe("/api/symbol/AAPL/live");
});

test("a closed market is explained, not shown as an empty result", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/symbol/AAPL/live": { state: "closed", message: "The market is closed." } }).fn);
  render(<LiveCheck symbol="AAPL" />);
  fireEvent.click(screen.getByRole("button", { name: "Run live check" }));
  expect(await screen.findByText("The market is closed.")).toBeInTheDocument();
});

test("suggested levels show entry, stop, target and hold", () => {
  render(<PlanTiles side="buy" plan={{ entry: "100.00", stop: "97.00", target: "106.00", risk_pct: "3.0", reward_risk: "2", hold: "close the same day" }} />);
  expect(screen.getByText("$97.00")).toBeInTheDocument();
  expect(screen.getByText("$106.00")).toBeInTheDocument();
  expect(screen.getByText("close the same day")).toBeInTheDocument();
});
