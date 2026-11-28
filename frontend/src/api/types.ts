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
  by_account?: { account: string; qty: string; market_value: Money | null; day_pnl: Money | null; total_pnl: Money | null }[];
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
  | { type: "status"; data: StatusView }
  | { type: "signals"; data: Signal[] }
  | { type: "guard"; data: Guard }
  | { type: "in_play"; data: InPlayRow[] };

export interface LiveState {
  portfolio: PortfolioView | null;
  goals: GoalsView | null;
  regime: Regime | null;
  status: StatusView | null;
  signals: Signal[] | null;
  guard: Guard | null;
  in_play: InPlayRow[] | null;
  /** True from the first valid message on a socket until it closes. Numbers held while false are the last ones seen. */
  connected: boolean;
}

export interface Signal {
  id: number;
  day: string;
  symbol: string;
  setup: string;
  style: "intraday" | "swing";
  side: "long" | "short";
  entry_low: Money;
  entry_high: Money;
  stop: Money;
  target: Money;
  reward_risk: string;
  shares: number;
  risk_usd: Money;
  valid_until: string;
  invalidate_price: Money;
  warnings: string[];
  reasons: string[];
  score: number;
  checklist: { ok: boolean; text: string }[];
  created_at: string;
  state: "open" | "expired" | "target" | "stop" | "timeout";
  touched_at: string | null;
  last_price: Money | null;
  resolved_at: string | null;
  exit_price: Money | null;
  r_multiple: string | null;
  paper: boolean;
  action: "taken" | "skipped" | null;
  opinion_verdict: "agree" | "caution" | "disagree" | null;
  opinion_text: string | null;
}

export interface Guard {
  state: "open" | "a_plus_only" | "paused" | "unknown" | "stale";
  reasons: string[];
  trades_today: number;
  max_trades: number;
  loss_used_usd: Money | null;
  loss_limit_usd: Money | null;
  streak_losses: number;
  time_warning: string | null;
}

export interface InPlayRow {
  symbol: string;
  change_pct: Percent | null;
  rvol: string | null;
}

export interface Bar {
  symbol: string;
  ts: string;
  open: Money;
  high: Money;
  low: Money;
  close: Money;
  volume: number;
}

export interface SetupStats {
  trades: number;
  win_rate: string;
  avg_win_r: string;
  avg_loss_r: string;
  expectancy_r: string;
  max_drawdown_r: string;
}

export interface RecordView {
  engine: SetupStats;
  you: SetupStats;
  sonnet_agreed: SetupStats;
  sonnet_disagreed: SetupStats;
  setups: Record<string, { live: boolean; practice?: boolean; backtest: SetupStats | null; recent: SetupStats }>;
  paused: string[];
}

export interface EquityPoint {
  day: string;
  equity: Money;
}

export interface SettingsView {
  goals: { daily_pct: string; weekly_pct: string; monthly_pct: string; daily_usd: string | null };
  risk: { daily_loss_limit_pct: string; daily_loss_limit_usd: string | null; pdt_warn_equity: string };
  alerts: {
    max_per_hour: number;
    cooldown_minutes: number;
    quiet_start: string | null;
    quiet_end: string | null;
  };
  signals: { paper_mode: boolean; risk_per_trade_pct: string; max_trades_per_day: number };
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

export interface Reading { name: string; value: string; stance: "bull" | "bear" | "neutral"; note: string }

export interface NewsItem {
  id?: string;
  summary?: string;
  image?: string;
  symbols?: string[];
  title: string;
  source: string;
  url: string;
  ts: string;
  catalyst: string | null;
  lean: "bullish" | "bearish" | "neutral";
  category?: "world" | "us" | "financial" | "mine";
}

export interface IndicativePlan {
  entry: string;
  stop: string;
  target: string;
  risk_pct: string;
  reward_risk: string;
  hold: string;
}

export interface LiveRule {
  setup: string;
  side: "long" | "short";
  status: "firing" | "fired_earlier" | "not_met";
  allowed: boolean;
  plan: { entry_low: string; entry_high: string; stop: string; target: string; reward_risk: string } | null;
}

export interface LiveCheckView {
  state: "ok" | "closed" | "no_data";
  message?: string;
  price?: string;
  vwap?: string | null;
  rvol?: string | null;
  gap_pct?: string | null;
  range_high?: string | null;
  range_low?: string | null;
  as_of?: string;
  rules?: LiveRule[];
  verdict?: string;
  caution?: string;
}

export interface LearningDay {
  day: string;
  lesson_id: string;
  symbol: string | null;
  example: string;
}

export interface MorningEntry {
  symbol: string;
  side: "buy" | "short" | "watch";
  style: "day" | "swing";
  setup?: "trend" | "day" | "bounce_short";
  gap_pct?: string | null;
  conviction: number;
  close: string;
  change_pct: string;
  atr_pct: string;
  two_pct_days: string;
  support: string;
  resistance: string;
  as_of: string;
  news_lean: "bullish" | "bearish" | "neutral";
  why: string[];
  against: string[];
  plan?: IndicativePlan | null;
  source: "scan" | "watchlist";
  readings: Reading[];
  news: NewsItem[];
}

export interface MorningView {
  as_of: string | null;
  picks: MorningEntry[];
  watchlist: MorningEntry[];
  no_data?: string[];
  building: boolean;
}

export interface TechnicalsView {
  symbol: string;
  as_of: string;
  close: string;
  atr_pct: string;
  two_pct_days: string;
  support: string;
  resistance: string;
  readings: Reading[];
}

export interface SymbolFacts {
  symbol: string;
  name: string;
  price: string;
  change_pct: string | null;
  previous_close: string | null;
  market_cap: number | null;
  pe: string | null;
  beta: string | null;
  avg_volume: number | null;
  high_52w: string | null;
  low_52w: string | null;
  dividend_yield: string | null;
  sector: string | null;
  industry: string | null;
  type: string | null;
  summary: string;
}

export interface SymbolView {
  info: SymbolFacts;
  technicals: TechnicalsView | null;
  analysis: MorningEntry | null;
  news: NewsItem[];
  watching: boolean;
}

export interface PaperRow {
  id: number;
  symbol: string;
  side: "long" | "short";
  style: "day" | "swing";
  source: "morning" | "trade_now" | "search" | "strategy";
  setup: string | null;
  qty: number;
  entry: string;
  stop: string;
  target: string;
  risk_usd: string;
  opened_at: string;
  state: "open" | "target" | "stop" | "timeout" | "manual" | "override"; // override: sold by you
  exit_price: string | null;
  closed_at: string | null;
  pnl: string | null;
  r_multiple: string | null;
  price: string | null;
}

export interface PaperView {
  start_balance: string;
  equity: string;
  cash: string;
  realized: string;
  unrealized: string;
  open: PaperRow[];
  closed: PaperRow[];
  stats: { trades: number; win_rate: string | null; expectancy_r: string | null };
}

export interface SearchHit { symbol: string; name: string; type: string; exchange: string }

export interface AccountRow {
  id: string; // masked
  kind: "regular" | "day";
  name?: string | null;
  is_new?: boolean;
  first_seen?: string | null;
  equity: Money;
  day_change: Money | null;
  day_pct: Percent | null;
  realized: Money | null;
  unrealized: Money | null;
}
export interface AccountGroup {
  count: number;
  equity: Money | null;
  day_change: Money | null;
  day_pct: Percent | null;
  realized: Money | null;
  unrealized: Money | null;
}
export interface CalendarDay {
  day: string;
  pnl: Money | null;
  pct: Percent | null;
}
export interface AccountsView {
  month: string;
  accounts: AccountRow[];
  all: AccountGroup;
  day: AccountGroup;
  regular: AccountGroup;
  calendar: CalendarDay[];
  month_gain: Money | null;
  month_gain_pct: Percent | null;
}

export interface HarvestCandidate {
  symbol: string;
  account: string;
  kind: "regular" | "day";
  qty: string;
  avg_cost: Money;
  price: Money;
  loss: Money;
  loss_pct: Percent;
  sector: string | null;
  replacements: string[];
  notes: string[];
}
export interface HarvestView {
  candidates: HarvestCandidate[];
  total_loss: Money;
  skipped_shorts: number;
  caveats: string[];
  as_of: string;
  cached: boolean;
}

export interface MarketRow {
  symbol: string;
  name: string;
  price: Money;
  change_pct: Percent | null;
}

export interface LearningNote {
  id: number;
  created_at: string;
  text: string;
  symbol: string | null;
  source: string;
}

export interface AutopilotResult {
  action: "open" | "close";
  symbol: string;
  ok: boolean;
  trade_id?: number;
  qty?: number;
  entry?: string;
  side?: "long" | "short";
  style?: "day" | "swing";
  stop?: string;
  target?: string;
  waiting?: boolean;
  note: string;
}

export interface AutopilotDay {
  day: string;
  status: "planned" | "executed" | "skipped" | "failed";
  summary: string;
  note: string;
  plan: { summary?: string; strategy?: string; trades?: { symbol: string; side: string; style: string; stop: string; target: string; reason: string }[]; closes?: { symbol: string; reason: string }[] };
  results: AutopilotResult[];
  created_at: string;
  executed_at: string | null;
}

export interface AutopilotView {
  enabled: boolean;
  unavailable: string | null;
  account: PaperView;
  days: AutopilotDay[];
}

export type ChartRange = "1D" | "1W" | "1M" | "3M" | "6M" | "1Y" | "5Y";
export interface HistoryPoint { t: string; v: number | string }
export interface MarketHistoryView { symbol: string; range: ChartRange; points: HistoryPoint[] }
export interface PortfolioHistoryView { range: ChartRange; since: string | null; points: HistoryPoint[] }

export interface PostMortemSuggestion { change: string; goal: "losses" | "profits"; evidence: string; confidence: "low" | "medium" | "high" }

export interface PostMortemView {
  summary: { n: number; total: string };
  advice: { went_wrong: string[]; why: string[]; learnings: string[]; suggestions: PostMortemSuggestion[] };
  saved: boolean;
  day: string;
  ran_at?: string;
  cached?: boolean;
}

export interface RuleRow { key: string; label: string; kind: "bool" | "number"; value: string; default: string; changed: boolean }
export interface RulesView { rules: RuleRow[]; log: { at: string; label: string; old: string; new: string; reason: string }[] }

export interface LongTermPlan {
  status: "buy_zone" | "wait_pullback" | "wait_trend";
  status_text: string;
  entry_low: string;
  entry_high: string;
  target: string | null;
  target_note: string;
  upside_pct: string | null;
  review_below: string;
  downside_pct: string;
  time: { analyst_months: number | null; pace_months: number | null; pace_label: string; pace_pct: string | null };
}

export interface LongTermPick {
  symbol: string;
  name: string;
  sector: string;
  price: string;
  score: number;
  facts: string[];
  flags: string[];
  plan: LongTermPlan;
}

export interface LongTermView { as_of: string; stocks: LongTermPick[]; etfs: LongTermPick[]; screened: number; note: string }

export interface CalendarItem {
  date: string;
  time: string;
  kind: "macro" | "earnings" | "ipo";
  title: string;
  detail: string;
  symbol?: string;
  mine?: boolean;
}
export interface CalendarView {
  as_of: string;
  days: number;
  macro: CalendarItem[];
  earnings: CalendarItem[];
  ipos: CalendarItem[];
}

export interface StrategyStats {
  trades: number;
  win_rate: string | null;
  net: string;
  profit_factor: string | null;
  max_drawdown: string;
  expectancy_r: string | null;
  curve: string[];
}
export interface StrategyCard {
  id: string; name: string; note: string; active_today: boolean; stats: StrategyStats;
  custom: boolean; review: string | null; styles: string[];
  limits: { risk_factor: string | null; max_new_trades: number | null; max_position_pct: number | null };
}
export interface StrategyReview { verdict: "ok" | "adjust" | "unclear"; summary: string; concerns: string[]; suggestions: string[]; text: string }
export interface StrategiesView {
  strategies: StrategyCard[];
  schedule: { default: string; weekdays: (string | null)[]; days: { day: string; strategy: string }[]; today: string };
}

export interface RealTrade {
  id: string;
  account: string; // masked
  symbol: string;
  side: "long" | "short";
  qty: string;
  entry: Money;
  exit: Money;
  pnl: Money;
  pnl_pct: Percent | null;
  closed_at: string;
}
export interface RealTradesView { trades: RealTrade[]; error: string | null; available: boolean }

export interface FeedbackItem {
  id: string; // f:12 belongs to a strategy, n:7 is a general note
  created_at: string;
  day: string;
  strategy: string | null;
  kind: "went_wrong" | "why" | "learning" | "suggestion" | "lesson" | "note";
  text: string;
  source: string;
  general: boolean;
}
export interface FeedbackView { strategy: string; items: FeedbackItem[] }

export interface RunOrder { symbol: string; side: "long" | "short"; style: "day" | "swing"; reason: string; trade_id: number; qty: number; entry: string; stop: string; target: string; cost: string; risk: string }
export interface RunSkipped { symbol: string; side: "long" | "short"; style: "day" | "swing"; reason: string; note: string }
export interface StrategyRun {
  id: number; strategy: string; strategy_name: string; ran_at: string; market_open: boolean; summary: string;
  orders: RunOrder[]; skipped: RunSkipped[];
  totals: { placed: number; skipped: number; cost: string; risk: string; cash_after: string };
}
