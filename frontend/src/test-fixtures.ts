import type {
  GoalProgress, GoalsView, LiveState, PortfolioView, PositionView, StatusView,
} from "./api/types";

export const position = (over: Partial<PositionView> = {}): PositionView => ({
  symbol: "NVDA", qty: "10", market_value: "1200", price: "120", day_pnl: "24.5", total_pnl: "200",
  accounts: ["••4821"], price_source: "alpaca", ...over,
});

export const portfolio = (over: Partial<PortfolioView> = {}): PortfolioView => ({
  equity: "50650", buying_power: "41200", day_pnl: "650", day_pnl_pct: "1.3",
  realized_today: "238", open_day_pnl: "412", positions: [position()],
  as_of: "2026-11-05T15:13:00Z", synced_at: "2026-11-05T15:13:00Z", is_stale: false,
  trading_day: "2026-11-05", baseline_equity: "50000", realized_broker: "238",
  realized_failed: false, unpriced_symbols: [], day_pnl_complete: true,
  baseline_approximate: false, ...over,
});

export const goal = (over: Partial<GoalProgress> = {}): GoalProgress => ({
  name: "today", actual_pct: "1.3", target_pct: "2", actual_usd: "650", target_usd: "1000",
  progress: "0.65", pace: "on_track", trading_day: 1, trading_days_total: 1, missing_days: 0,
  has_estimates: false, ...over,
});

export const goals = (over: Partial<GoalsView> = {}): GoalsView => ({
  today: goal(),
  week: goal({ name: "week", actual_pct: "4.1", target_pct: "10", actual_usd: "2050", target_usd: "5000", progress: "0.41", trading_day: 3, trading_days_total: 5 }),
  month: goal({ name: "month", actual_pct: "4.1", target_pct: "40", actual_usd: "2050", target_usd: "20000", progress: "0.1", trading_day: 4, trading_days_total: 21 }),
  today_known: true, alerts_allowed: true, goal_hit: false, loss_limit_hit: false,
  loss_limit_used_usd: "0", loss_limit_usd: "500", pdt_warning: false,
  calendar: [
    { day: "2026-11-02", pnl: "400", pct: "0.8", complete: true },
    { day: "2026-11-03", pnl: "-150", pct: "-0.3", complete: true },
    { day: "2026-11-04", pnl: null, pct: null, complete: false },
  ],
  ...over,
});

export const status = (robinhood: "live" | "down" | "reauth" = "live"): StatusView => ({
  sources: {
    alpaca: { state: "live", last_ok: "2026-11-05T15:14:00Z", detail: null },
    yahoo: { state: "live", last_ok: "2026-11-05T15:14:00Z", detail: null },
    robinhood: { state: robinhood, last_ok: "2026-11-05T15:13:00Z", detail: null },
  },
  jobs: {}, stream: { state: "running", detail: null }, market_open: true,
  robinhood_paused: robinhood === "reauth",
  reconnect_command: "python -m mytrader.robinhood_login", demo: false,
});

export const live = (over: Partial<LiveState> = {}): LiveState => ({
  portfolio: portfolio(), goals: goals(), regime: null, status: status(),
  signals: null, guard: null, in_play: null, connected: true, ...over,
});

/** Answer fetch by path; anything unlisted is a 404. */
export function stubFetch(routes: Record<string, unknown | ((init?: RequestInit) => Response)>) {
  const calls: { url: string; init?: RequestInit }[] = [];
  const fn = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    const hit = routes[url] ?? routes[url.split("?")[0]];
    if (hit === undefined) return new Response("{}", { status: 404 });
    if (typeof hit === "function") return (hit as (i?: RequestInit) => Response)(init);
    return new Response(JSON.stringify(hit), { status: 200, headers: { "content-type": "application/json" } });
  };
  return { fn, calls };
}
