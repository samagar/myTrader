import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { stubFetch } from "../test-fixtures";
import { Strategy } from "./Strategy";

afterEach(() => { vi.unstubAllGlobals(); });

const account = { start_balance: "20000", equity: "20120.00", cash: "15000.00", realized: "-163.00", unrealized: "120.00", open: [], closed: [], stats: { trades: 8, win_rate: "0.375", expectancy_r: "-0.2" } };
const day = {
  day: "2026-11-12", status: "executed", summary: "Take the strongest idea.", note: "",
  plan: { trades: [{ symbol: "AAA", side: "long", style: "swing", stop: "48", target: "54", reason: "Trend with volume." }], closes: [] },
  results: [{ action: "open", symbol: "AAA", ok: true, trade_id: 7, qty: 100, entry: "50.00", note: "Trend with volume." }],
  created_at: "2026-11-12T14:16:00Z", executed_at: "2026-11-12T14:31:00Z",
};
const view = { enabled: true, unavailable: null, account, days: [day] };
const rules = { rules: [
  { key: "orb_direction", label: "Day trades enter only in Sonnet's direction", kind: "bool", value: "on", default: "on", changed: false },
  { key: "orb_minutes", label: "Minutes of opening range to wait", kind: "number", value: "10min", default: "10min", changed: false },
], log: [] };
const lim = (over: Record<string, unknown> = {}) => ({ risk_factor: null, max_new_trades: null, max_position_pct: null, ...over });
const stat = (over: Record<string, unknown> = {}) => ({ trades: 0, win_rate: null, net: "0", profit_factor: null, max_drawdown: "0", expectancy_r: null, curve: [], ...over });
const strategies = {
  strategies: [
    { id: "orb", name: "Opening range plus trend", note: "Swing at the open, day trades on the range break.", active_today: true, custom: false, review: null, styles: ["day", "swing"], limits: lim(), stats: stat({ trades: 8, win_rate: "0.375", net: "-163", profit_factor: "0.70", max_drawdown: "-412", expectancy_r: "-0.20", curve: ["0", "50", "-100", "-163"] }) },
    { id: "swing", name: "Swing only", note: "No day trades.", active_today: false, custom: false, review: null, styles: ["swing"], limits: lim(), stats: stat() },
    { id: "defensive", name: "Defensive", note: "Half the risk.", active_today: false, custom: false, review: null, styles: ["day", "swing"], limits: lim({ risk_factor: "0.5", max_new_trades: 4, max_position_pct: 20 }), stats: stat() },
  ],
  schedule: { default: "orb", weekdays: [null, null, null, null, null], days: [{ day: "2026-11-20", strategy: "swing" }], today: "orb" },
};
const pickStrategy = (re: RegExp) => fireEvent.click(within(screen.getByRole("list", { name: "All entries" })).getByRole("button", { name: re }));
const routes = { "/api/autopilot": view, "/api/autopilot/rules": rules, "/api/learn/notes": [], "/api/autopilot/strategies": strategies };

test("the list is on the left and the details on the right: the active strategy opens with its real numbers", async () => {
  vi.stubGlobal("fetch", stubFetch(routes).fn);
  render(<Strategy />);
  const detail = await screen.findByRole("article", { name: "Opening range plus trend" });
  expect(within(detail).getAllByText("38%").length).toBeGreaterThan(0);
  expect(within(detail).getByText(/Only 8 closed trades so far/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Latest plan/ }));
  expect(await screen.findByText("Take the strongest idea.")).toBeInTheDocument();
  expect(screen.getByText(/100 shares at \$50.00/)).toBeInTheDocument();
});

test("Rules in force and Post-mortem sit beside each other and open as drawers", async () => {
  vi.stubGlobal("fetch", stubFetch({ ...routes, "/api/postmortem/run": { summary: { n: 1, total: "-5" }, saved: false, day: "2026-11-16", advice: { went_wrong: ["Chased a break."], why: [], learnings: [], suggestions: [] } } }).fn);
  render(<Strategy />);
  fireEvent.click(await screen.findByRole("button", { name: "Rules in force" }));
  const rulesDrawer = screen.getByRole("dialog", { name: "Rules in force" });
  expect(await within(rulesDrawer).findByLabelText("Minutes of opening range to wait")).toHaveValue(10);
  fireEvent.click(within(rulesDrawer).getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog", { name: "Rules in force" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Post-mortem" }));
  expect(await screen.findByRole("dialog", { name: "Post-mortem" })).toBeInTheDocument();
  expect(await screen.findByText("Chased a break.")).toBeInTheDocument();
  expect(screen.queryByText(/Learnings from post-mortems/)).toBeNull(); // learnings are not listed here
});

test("a missing key is explained, and there are no manual plan or order buttons", async () => {
  vi.stubGlobal("fetch", stubFetch({ ...routes, "/api/autopilot": { ...view, unavailable: "Add an Anthropic key (ANTHROPIC_API_KEY in .env) so Sonnet can make the calls." } }).fn);
  render(<Strategy />);
  expect(await screen.findByRole("alert")).toHaveTextContent("ANTHROPIC_API_KEY");
  for (const name of [/Plan now/, /Place orders now/, /Pause/]) expect(screen.queryByRole("button", { name })).toBeNull();
  expect(screen.getByRole("button", { name: "Post-mortem" })).toBeInTheDocument();
});

test("changing a rule sends it and shows the new value", async () => {
  const next = { change: {}, rules: [{ ...rules.rules[0] }, { ...rules.rules[1], value: "15min", changed: true }], log: [] };
  const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
  const f = stubFetch({ ...routes, "/api/autopilot/rules": (init?: RequestInit) => json(init?.method === "POST" ? next : rules) });
  vi.stubGlobal("fetch", f.fn);
  render(<Strategy />);
  fireEvent.click(await screen.findByRole("button", { name: "Rules in force" }));
  const input = await screen.findByLabelText("Minutes of opening range to wait");
  fireEvent.change(input, { target: { value: "15" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(f.calls.some((c) => c.init?.method === "POST" && c.url === "/api/autopilot/rules")).toBe(true));
  await waitFor(() => expect(screen.getByLabelText("Minutes of opening range to wait")).toHaveValue(15));
});

test("the strategies show their own record, and the one running today is marked", async () => {
  vi.stubGlobal("fetch", stubFetch(routes).fn);
  render(<Strategy />);
  const list = await screen.findByRole("list", { name: "All entries" });
  expect(within(list).getByText("Today")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /^Strategies/ }));
  expect(within(screen.getByRole("list", { name: "All entries" })).getAllByRole("button")).toHaveLength(4); // the three, and Add strategy
  fireEvent.click(screen.getByRole("button", { name: /^All/ }));
  fireEvent.click(screen.getByRole("button", { name: /Performance by strategy/ }));
  const table = await screen.findByRole("region", { name: "Performance by strategy" });
  expect(within(table).getByText("0.70")).toBeInTheDocument();
  expect(within(table).getByText("-0.20")).toBeInTheDocument();
});

test("picking Swing only drops the day-trade line from the plain terms, and Defensive halves the risk shown", async () => {
  vi.stubGlobal("fetch", stubFetch(routes).fn);
  render(<Strategy />);
  const terms = () => screen.getByRole("region", { name: "In plain terms" });
  await screen.findByRole("region", { name: "In plain terms" });
  expect(within(terms()).getByText("Day trades")).toBeInTheDocument();
  pickStrategy(/Swing only/);
  expect(within(terms()).queryByText("Day trades")).toBeNull();
  pickStrategy(/Defensive/);
  expect(within(terms()).getByText(/Risk 0.5% of the account/)).toBeInTheDocument(); // the usual 1% halved
});

test("choosing a strategy for a weekday sends it, and an upcoming one-day choice can be removed", async () => {
  const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
  const f = stubFetch({ ...routes, "/api/autopilot/schedule": () => json({ ...strategies, schedule: { ...strategies.schedule, weekdays: ["swing", null, null, null, null] } }) });
  vi.stubGlobal("fetch", f.fn);
  render(<Strategy />);
  fireEvent.click(await screen.findByRole("button", { name: /^Schedule Config/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Mon" }));
  fireEvent.click(within(screen.getByRole("listbox", { name: "Mon options" })).getByRole("button", { name: "Swing only" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Mon" })).toHaveTextContent("Swing only"));
  const sent = f.calls.find((c) => c.url === "/api/autopilot/schedule");
  expect(JSON.parse(String(sent?.init?.body))).toEqual({ when: "mon", strategy: "swing" });
  fireEvent.click(screen.getByRole("button", { name: "Remove 2026-11-20" }));
  await waitFor(() => expect(f.calls.filter((c) => c.url === "/api/autopilot/schedule")).toHaveLength(2));
  expect(JSON.parse(String(f.calls.filter((c) => c.url === "/api/autopilot/schedule")[1].init?.body))).toEqual({ when: "2026-11-20", strategy: null });
});

test("each strategy shows only the feedback from days it ran, compactly, and an item can be removed", async () => {
  const items = [
    { id: "f:1", created_at: "2026-11-17T22:00:00Z", day: "2026-11-17", strategy: "orb", kind: "learning", text: "Shorts did best.", source: "postmortem", general: false },
    { id: "n:4", created_at: "2026-11-16T22:00:00Z", day: "2026-11-16", strategy: "orb", kind: "suggestion", text: "Skip breaks against the bet.", source: "postmortem", general: false },
  ];
  const f = stubFetch({ ...routes, "/api/autopilot/feedback": { strategy: "orb", items } });
  vi.stubGlobal("fetch", f.fn);
  render(<Strategy />);
  const fb = await screen.findByRole("region", { name: "Feedback" });
  expect(await within(fb).findByText("Shorts did best.")).toBeInTheDocument();
  expect(within(fb).getByText("Skip breaks against the bet.")).toBeInTheDocument();
  expect(within(fb).queryByText(/General/)).toBeNull(); // no notes shared across every strategy
  fireEvent.click(within(fb).getByRole("button", { name: "Remove feedback: Shorts did best." }));
  await waitFor(() => expect(f.calls.some((c) => c.init?.method === "DELETE" && c.url === "/api/autopilot/feedback/f%3A1")).toBe(true));
});

test("Strategies, Configs and Reports are filters over one list, and every strategy has a button to make it the default", async () => {
  const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
  const f = stubFetch({ ...routes, "/api/autopilot/schedule": () => json({ ...strategies, schedule: { ...strategies.schedule, default: "swing" } }) });
  vi.stubGlobal("fetch", f.fn);
  render(<Strategy />);
  await screen.findByRole("article", { name: "Opening range plus trend" });
  const filters = screen.getByRole("group", { name: "Show" });
  fireEvent.click(within(filters).getByRole("button", { name: /^Reports/ }));
  const list = () => within(screen.getByRole("list", { name: "All entries" }));
  expect(list().queryByText("Swing only")).toBeNull();
  expect(list().queryByText("Schedule")).toBeNull();
  expect(list().getByText("Latest plan")).toBeInTheDocument();
  expect(list().getByText("Practice scorecard")).toBeInTheDocument(); // moved here from Learn
  expect(list().getByText("Track record")).toBeInTheDocument();
  fireEvent.click(within(filters).getByRole("button", { name: /^Strategies/ }));
  pickStrategy(/Swing only/);
  fireEvent.click(await screen.findByRole("button", { name: "Use as default" }));
  await waitFor(() => expect(f.calls.some((c) => c.url === "/api/autopilot/schedule")).toBe(true));
  expect(JSON.parse(String(f.calls.find((c) => c.url === "/api/autopilot/schedule")?.init?.body))).toEqual({ when: "default", strategy: "swing" });
  expect(await screen.findByText("This is the default")).toBeInTheDocument();
});

test("a strategy you write is reviewed by Sonnet first and only then can be saved as a custom one", async () => {
  const review = { verdict: "adjust", summary: "Workable with a clearer exit.", concerns: ["No exit rule."], suggestions: ["Say when to sell."], text: "Workable with a clearer exit." };
  const custom = { id: "custom-1", name: "Quiet swings", note: "Only swing trades, small size.", active_today: false, custom: true, review: review.text, styles: ["swing"], limits: lim({ risk_factor: "0.5" }), stats: stat() };
  const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
  const f = stubFetch({ ...routes, "/api/autopilot/strategies/review": () => json(review), "/api/autopilot/strategies": (init?: RequestInit) => json(init?.method === "POST" ? { id: "custom-1", ...strategies, strategies: [...strategies.strategies, custom] } : strategies) });
  vi.stubGlobal("fetch", f.fn);
  render(<Strategy />);
  fireEvent.click(await screen.findByRole("button", { name: /Add strategy/ }));
  const save = screen.getByRole("button", { name: "Save as custom strategy" });
  expect(save).toBeDisabled(); // not before a review
  fireEvent.change(screen.getByLabelText("Strategy name"), { target: { value: "Quiet swings" } });
  fireEvent.change(screen.getByLabelText("How it should trade"), { target: { value: "Only swing trades in strong sectors, small size, three a day." } });
  fireEvent.click(screen.getByRole("button", { name: "Day trades" })); // off: swing only
  fireEvent.click(screen.getByRole("button", { name: "Review with Sonnet" }));
  const box = await screen.findByRole("region", { name: "Sonnet's review" });
  expect(within(box).getByText("Workable with changes")).toBeInTheDocument();
  expect(within(box).getByText("No exit rule.")).toBeInTheDocument();
  const sent = JSON.parse(String(f.calls.find((c) => c.url === "/api/autopilot/strategies/review")?.init?.body));
  expect(sent).toMatchObject({ name: "Quiet swings", styles: ["swing"] });
  fireEvent.change(screen.getByLabelText("Strategy name"), { target: { value: "Quiet swings 2" } });
  expect(screen.queryByRole("region", { name: "Sonnet's review" })).toBeNull(); // an edit needs a fresh review
  fireEvent.click(screen.getByRole("button", { name: "Review with Sonnet" }));
  await screen.findByRole("region", { name: "Sonnet's review" });
  fireEvent.click(screen.getByRole("button", { name: "Save as custom strategy" }));
  const article = await screen.findByRole("article", { name: "Quiet swings" });
  expect(within(article).getByText("Custom")).toBeInTheDocument();
  expect(f.calls.some((c) => c.init?.method === "POST" && c.url === "/api/autopilot/strategies")).toBe(true);
});

test("Run now asks first, then shows a summary of every order it placed and keeps earlier runs", async () => {
  const run = {
    id: 5, strategy: "orb", strategy_name: "Opening range plus trend", ran_at: "2026-11-19T15:10:00Z", market_open: true, summary: "One swing, one day trade.",
    orders: [
      { symbol: "AAA", side: "long", style: "swing", reason: "Trend with volume.", trade_id: 11, qty: 100, entry: "50", stop: "48", target: "54", cost: "5000.00", risk: "200.00" },
      { symbol: "BBB", side: "short", style: "day", reason: "Gap down, fading.", trade_id: 12, qty: 80, entry: "20", stop: "21", target: "18", cost: "1600.00", risk: "80.00" },
    ],
    skipped: [{ symbol: "CCC", side: "long", style: "swing", reason: "x", note: "No live price right now." }],
    totals: { placed: 2, skipped: 1, cost: "6600.00", risk: "280.00", cash_after: "13400.00" },
  };
  const older = { ...run, id: 4, ran_at: "2026-11-18T15:10:00Z", summary: "Yesterday.", totals: { ...run.totals, placed: 1 } };
  const json = (v: unknown) => new Response(JSON.stringify(v), { status: 200, headers: { "content-type": "application/json" } });
  const f = stubFetch({ ...routes, "/api/autopilot/strategies/orb/run": () => json(run), "/api/autopilot/strategies/orb/runs": [older] });
  vi.stubGlobal("fetch", f.fn);
  render(<Strategy />);
  fireEvent.click(await screen.findByRole("button", { name: "Run now on practice account" }));
  expect(f.calls.some((c) => c.url.endsWith("/run"))).toBe(false); // it asks before placing anything
  fireEvent.click(screen.getByRole("button", { name: "Place orders" }));
  const box = (await screen.findByText("One swing, one day trade.")).closest("section") as HTMLElement;
  expect(box).toHaveAttribute("aria-label", "Run summary");
  const orders = within(box).getByRole("list", { name: "Orders placed" });
  expect(within(orders).getByText("AAA")).toBeInTheDocument();
  expect(within(orders).getByText("BBB")).toBeInTheDocument();
  expect(within(orders).getByText(/100 shares at \$50.00/)).toBeInTheDocument();
  expect(within(box).getByText(/2 orders/)).toBeInTheDocument();
  expect(within(box).getByRole("list", { name: "Left out" })).toHaveTextContent("No live price right now.");
  expect(await screen.findByRole("region", { name: "Earlier runs" })).toHaveTextContent("1 order");
  expect(f.calls.find((c) => c.url.endsWith("/run"))?.init?.method).toBe("POST");
});

test("a run that cannot start says why", async () => {
  const bad = () => new Response(JSON.stringify({ detail: "The morning list has no ideas yet, so there is nothing to trade." }), { status: 409, headers: { "content-type": "application/json" } });
  vi.stubGlobal("fetch", stubFetch({ ...routes, "/api/autopilot/strategies/orb/run": bad }).fn);
  render(<Strategy />);
  fireEvent.click(await screen.findByRole("button", { name: "Run now on practice account" }));
  fireEvent.click(screen.getByRole("button", { name: "Place orders" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("no ideas yet");
});

test("Limits and alerts is a config entry in the Strategy list, now that there is no Settings page", async () => {
  const settings = {
    goals: { daily_pct: "2", weekly_pct: "10", monthly_pct: "40", daily_usd: "60" }, risk: { daily_loss_limit_pct: "1", daily_loss_limit_usd: "30", pdt_warn_equity: "27500" },
    alerts: { max_per_hour: 6, cooldown_minutes: 30, quiet_start: null, quiet_end: null }, signals: { paper_mode: true, risk_per_trade_pct: "0.5", max_trades_per_day: 5 }, ai: { monthly_budget_usd: "20", warn_pct: 80, pause_pct: 100 },
  };
  vi.stubGlobal("fetch", stubFetch({ ...routes, "/api/settings": settings, "/api/goals": { today: { actual_usd: "5", target_usd: "60" }, goal_hit: false, loss_limit_hit: false, loss_limit_usd: "30", loss_limit_used_usd: "0" } }).fn);
  render(<Strategy />);
  fireEvent.click(await screen.findByRole("button", { name: /Limits and alerts/ }));
  expect(await screen.findByRole("form", { name: "Limits" })).toBeInTheDocument();
  expect(screen.getByRole("form", { name: "Alerts" })).toBeInTheDocument();
});
