import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { PaperRow, PositionView } from "../api/types";
import { PositionStrip } from "./PositionStrip";

const names = new Map([["••4821", "IRA"], ["••9999", "Joint"]]);
const holding = (over: Partial<PositionView> = {}): PositionView => ({
  symbol: "NVDA", qty: "12", market_value: "1800.00", price: "150.00", day_pnl: "-14.40", total_pnl: "220.50", accounts: ["••4821", "••9999"],
  by_account: [
    { account: "••4821", qty: "10", market_value: "1500.00", day_pnl: "-12.00", total_pnl: "200.00" },
    { account: "••9999", qty: "2", market_value: "300.00", day_pnl: "-2.40", total_pnl: "20.50" },
  ],
  price_source: "alpaca", ...over,
});
const trade = (id: number, symbol: string, over: Partial<PaperRow> = {}): PaperRow => ({
  id, symbol, side: "long", style: "swing", source: "search", setup: null, qty: 138, entry: "27.66", stop: "25.00", target: "32.00", risk_usd: "300", opened_at: "2026-11-19T15:00:00Z",
  state: "open", exit_price: null, closed_at: null, pnl: "3.20", r_multiple: null, price: "27.69", ...over,
} as PaperRow);

test("shows nothing when you hold or trade nothing in the symbol", () => {
  const { container } = render(<PositionStrip symbol="AAPL" holdings={[holding()]} practice={[trade(1, "MSFT")]} autopilot={[]} accountNames={names} />);
  expect(container).toBeEmptyDOMElement();
});

test("one compact line per real account holding, practice trade and Autopilot trade in the symbol", () => {
  render(<PositionStrip symbol="NVDA" holdings={[holding()]} practice={[trade(1, "NVDA"), trade(2, "AAA")]} autopilot={[trade(3, "NVDA", { side: "short", qty: 1, entry: "22.00", pnl: "-2.15" })]} accountNames={names} />);
  const box = screen.getByRole("region", { name: "Your position" });
  const text = box.textContent ?? "";
    expect(text).toContain("IRA");
  expect(text).toContain("Joint");
  expect(text).toContain("total +$200.00");
  expect(text).toContain("today −$12.00");
  expect(within(box).getByText("Practice")).toBeInTheDocument();
  expect(text).toMatch(/Long\s*\$27\.66 × 138/);
  expect(text).toContain("stop $25.00 · target $32.00");
  expect(within(box).getByText("Autopilot")).toBeInTheDocument();
  expect(text).toMatch(/Short\s*\$22\.00 × 1/);
  expect(text).not.toContain("AAA");
});

test("a short real position reads as short", () => {
  render(<PositionStrip symbol="NVDA" holdings={[holding({ qty: "-5", by_account: undefined, accounts: ["••4821"] })]} practice={[]} autopilot={[]} accountNames={names} />);
  expect(screen.getByRole("region", { name: "Your position" })).toHaveTextContent(/Short/);
});
