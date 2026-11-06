// Shapes of the backend JSON (backend/mytrader/api/serialize.py): money and percents are
// decimal strings, unknown is null, dates and timestamps are ISO 8601 strings.

export type Money = string;
export type Percent = string;

export interface PositionView {
  symbol: string;
  qty: string;
  market_value: Money | null;
  price: Money | null;
  day_pnl: Money | null;
  total_pnl: Money | null;
  accounts: string[]; // masked, last four characters only
  price_source: "alpaca" | "broker" | "none";
}

export interface PortfolioView {
  equity: Money | null;
  buying_power: Money | null;
  day_pnl: Money | null;
  day_pnl_pct: Percent | null;
  realized_today: Money | null;
  open_day_pnl: Money | null;
  positions: PositionView[];
  as_of: string | null;
  synced_at: string | null;
  is_stale: boolean;
  trading_day: string;
  baseline_equity: Money | null;
  realized_broker: Money | null;
  realized_failed: boolean;
  unpriced_symbols: string[];
  day_pnl_complete: boolean;
  baseline_approximate: boolean;
}

export type Pace = "ahead" | "on_track" | "behind";

export interface GoalProgress {
  name: string;
  actual_pct: Percent | null;
  target_pct: Percent;
  actual_usd: Money | null;
  target_usd: Money | null;
  progress: string | null; // 1 means the target is met
  pace: Pace | null;
  trading_day: number;
  trading_days_total: number;
  missing_days: number;
  has_estimates: boolean;
}

export interface DayResult {
  day: string;
  pnl: Money | null;
  pct: Percent | null;
  complete: boolean;
}

export interface GoalsView {
  today: GoalProgress;
  week: GoalProgress;
  month: GoalProgress;
  today_known: boolean;
  alerts_allowed: boolean;
  goal_hit: boolean;
  loss_limit_hit: boolean;
  loss_limit_used_usd: Money | null;
  loss_limit_usd: Money | null;
  pdt_warning: boolean;
  calendar: DayResult[];
}

export type RegimeLabel = "Trend up" | "Trend down" | "Choppy";

/** The /api/regime reply is null until the first refresh. */
export interface Regime {
  label: RegimeLabel;
  reasons: string[];
  vix: string | null;
  vix_change: string | null;
  sectors_up: number | null;
  leaders: string[];
  laggards: string[];
  partial: boolean;
}

export type SourceState = "live" | "down" | "reauth";

export interface SourceStatus {
  state: SourceState;
  last_ok: string | null;
  detail: string | null;
}

export interface StatusView {
  sources: Record<string, SourceStatus>; // alpaca, yahoo, robinhood
  jobs: Record<string, unknown>;
  stream: { state: "running" | "stopped" | "failed"; detail: string | null };
  market_open: boolean;
  robinhood_paused: boolean;
  reconnect_command: string;
  demo: boolean;
}

export type LiveMessage =
  | { type: "portfolio"; data: PortfolioView }
  | { type: "goals"; data: GoalsView }
  | { type: "regime"; data: Regime | null }
  | { type: "status"; data: StatusView };

export interface LiveState {
  portfolio: PortfolioView | null;
  goals: GoalsView | null;
  regime: Regime | null;
  status: StatusView | null;
  /** True from the first valid message on a socket until it closes. Numbers held while false are the last ones seen. */
  connected: boolean;
}

export interface EquityPoint {
  day: string;
  equity: Money;
}

export interface SettingsView {
  goals: { daily_pct: string; weekly_pct: string; monthly_pct: string };
  risk: { daily_loss_limit_pct: string; pdt_warn_equity: string };
  alerts: {
    max_per_hour: number;
    cooldown_minutes: number;
    quiet_start: string | null;
    quiet_end: string | null;
  };
  ai: { monthly_budget_usd: string; warn_pct: number; pause_pct: number };
}

export interface AiUsageView {
  today: Money;
  week: Money;
  month: Money;
  by_feature: Record<string, Money>;
  by_model: Record<string, Money>;
  budget_usd: Money;
  budget_used_pct: Percent;
  can_spend: "ok" | "warn" | "paused";
}
