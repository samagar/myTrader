import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { LimitsPanel } from "./LimitsPanel";

afterEach(() => { vi.unstubAllGlobals(); });

const settings = {
  goals: { daily_pct: "2", weekly_pct: "10", monthly_pct: "40", daily_usd: "60" },
  risk: { daily_loss_limit_pct: "1", daily_loss_limit_usd: "30", pdt_warn_equity: "27500" },
  alerts: { max_per_hour: 6, cooldown_minutes: 30, quiet_start: null, quiet_end: null },
  signals: { paper_mode: true, risk_per_trade_pct: "0.5", max_trades_per_day: 5 },
  ai: { monthly_budget_usd: "20", warn_pct: 80, pause_pct: 100 },
};
const goals = { today: { name: "today", actual_pct: "0.4", target_pct: "2", actual_usd: "12.00", target_usd: "60", progress: "0.2", pace: null, trading_day: 1, trading_days_total: 1, missing_days: 0, has_estimates: false },
  week: {}, month: {}, today_known: true, alerts_allowed: true, goal_hit: false, loss_limit_hit: false, loss_limit_used_usd: "0", loss_limit_usd: "30", pdt_warning: false, calendar: [] };

test("goal and loss limit are in dollars, with today's figure on the Day accounts, and no weekly or monthly goal", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/settings": settings, "/api/goals": goals }).fn);
  render(<LimitsPanel />);
  const form = await screen.findByRole("form", { name: "Limits" });
  expect(within(form).getByLabelText("Daily goal ($)")).toHaveValue("60");
  expect(within(form).getByLabelText("Daily loss limit ($)")).toHaveValue("30");
  expect(within(form).getByLabelText("Most trades a day")).toHaveValue("5");
  expect(await within(form).findByLabelText("Today on your Day accounts")).toHaveTextContent("+$12.00");
  expect(screen.queryByLabelText(/Weekly goal/)).toBeNull();
  expect(screen.queryByLabelText(/Monthly goal/)).toBeNull();
});

test("saving the limits sends the dollar amounts, and a missing amount is explained without sending", async () => {
  const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
  const f = stubFetch({ "/api/settings": (init?: RequestInit) => json(init?.method === "PATCH" ? { ...settings, goals: { ...settings.goals, daily_usd: "80" } } : settings), "/api/goals": goals });
  vi.stubGlobal("fetch", f.fn);
  render(<LimitsPanel />);
  const form = await screen.findByRole("form", { name: "Limits" });
  fireEvent.change(within(form).getByLabelText("Daily loss limit ($)"), { target: { value: "" } });
  fireEvent.click(within(form).getByRole("button", { name: "Save limits" }));
  expect(await within(form).findByText("A dollar amount above 0.")).toBeInTheDocument();
  expect(f.calls.some((c) => c.init?.method === "PATCH")).toBe(false);
  fireEvent.change(within(form).getByLabelText("Daily loss limit ($)"), { target: { value: "40" } });
  fireEvent.change(within(form).getByLabelText("Daily goal ($)"), { target: { value: "80" } });
  fireEvent.click(within(form).getByRole("button", { name: "Save limits" }));
  await waitFor(() => expect(f.calls.some((c) => c.init?.method === "PATCH")).toBe(true));
  const body = JSON.parse(String(f.calls.find((c) => c.init?.method === "PATCH")?.init?.body));
  expect(body.goals.daily_usd).toBe("80");
  expect(body.risk.daily_loss_limit_usd).toBe("40");
  expect(body.signals.max_trades_per_day).toBe(5);
  expect(await within(form).findByText("Saved.")).toBeInTheDocument();
});

test("alerts keep their cap, cooldown and quiet hours", async () => {
  vi.stubGlobal("fetch", stubFetch({ "/api/settings": settings, "/api/goals": goals }).fn);
  render(<LimitsPanel />);
  const form = await screen.findByRole("form", { name: "Alerts" });
  expect(within(form).getByLabelText("Alerts per hour (most)")).toHaveValue("6");
  fireEvent.change(within(form).getByLabelText("Quiet hours start"), { target: { value: "22:00" } });
  fireEvent.click(within(form).getByRole("button", { name: "Save alerts" }));
  expect(await within(form).findByRole("alert")).toHaveTextContent("Set both quiet hours");
});
