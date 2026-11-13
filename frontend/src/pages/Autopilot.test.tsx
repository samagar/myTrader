import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { Autopilot } from "./Autopilot";

afterEach(() => { vi.unstubAllGlobals(); });

const row = { id: 7, symbol: "AAA", side: "long", style: "swing", source: "morning", setup: "trend", qty: 100, entry: "50.00", stop: "48.00", target: "54.00", risk_usd: "200.00", opened_at: "2026-11-12T14:31:00Z", state: "open", exit_price: null, closed_at: null, pnl: "120.00", r_multiple: null, price: "51.20" };
const account = { start_balance: "20000", equity: "20120.00", cash: "15000.00", realized: "0", unrealized: "120.00", open: [row], closed: [], stats: { trades: 0, win_rate: null, expectancy_r: null } };
const day = {
  day: "2026-11-12", status: "executed", summary: "Take the strongest idea.", note: "",
  plan: { trades: [{ symbol: "AAA", side: "long", style: "swing", stop: "48", target: "54", reason: "Trend with volume." }], closes: [] },
  results: [{ action: "open", symbol: "AAA", ok: true, trade_id: 7, qty: 100, entry: "50.00", note: "Trend with volume." }],
  created_at: "2026-11-12T14:16:00Z", executed_at: "2026-11-12T14:31:00Z",
};
const view = { enabled: true, unavailable: null, account, days: [day] };

test("shows the account, today's plan with Sonnet's reason, and the open position", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/autopilot": view }).fn);
  render(<Autopilot />);
  expect(await screen.findByText("Take the strongest idea.")).toBeInTheDocument();
  expect(screen.getByText(/100 shares at \$50.00/)).toBeInTheDocument();
  expect(screen.getAllByText("Trend with volume.").length).toBeGreaterThan(1); // in the plan and on the open row
  expect(screen.getByText("Orders placed")).toBeInTheDocument();
});

test("a missing key is explained and Plan now is disabled", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/autopilot": { ...view, unavailable: "Add an Anthropic key (ANTHROPIC_API_KEY in .env) so Sonnet can make the calls." } }).fn);
  render(<Autopilot />);
  expect(await screen.findByRole("alert")).toHaveTextContent("ANTHROPIC_API_KEY");
  expect(screen.getByRole("button", { name: "Plan now" })).toBeDisabled();
});

test("pausing sends the new setting", async () => {
  const { fn, calls } = stubFetch({ "/api/autopilot": view, "/api/autopilot/enabled": { ...view, enabled: false } });
  vi.stubGlobal("fetch", fn);
  render(<Autopilot />);
  fireEvent.click(await screen.findByRole("button", { name: /On · Pause/ }));
  expect(await screen.findByRole("button", { name: /Paused · Turn on/ })).toBeInTheDocument();
  const post = calls.find((c) => c.init?.method === "POST");
  expect(JSON.parse(String(post?.init?.body))).toEqual({ enabled: false });
});
