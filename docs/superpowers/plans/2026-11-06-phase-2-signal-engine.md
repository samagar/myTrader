# Phase 2: Signal Engine and Trade Tab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Trade tab that shows rule-based long and short signals with a full risk plan, backed by tested setups, guardrails, paper mode and a track record.

**Architecture:** Pure functions (indicators, setups, risk, score) feed a `SignalEngine` driven by the funnel scanner. A backtester replays the same setup code on history and gates which setups may go live. Signals persist in SQLite, resolve automatically, and reach the dashboard over the existing WebSocket.

**Tech Stack:** Existing Phase 1 stack, plus `pyarrow` (bar cache) and `anthropic` (Sonnet second opinion).

**Spec:** `docs/superpowers/specs/2026-11-04-mytrader-design.md` (§4, §5, §16 Phase 2)
**Visual reference:** https://claude.ai/artifact/HT444JmPavo5FJpaPneWVh (Trade board)

**Branch:** `phase-2-signals`, cut from `phase-1-foundation`. Phase 1 is unmerged because its live check is unfinished.

## Global Constraints

- **The app never places orders.** AI never generates signals; rules do.
- The Robinhood allowlist grows by exactly one read tool, `get_pnl_trade_history` (spec §4.5). Nothing else is added.
- Alpaca is reached through data clients and one GET-only assets call. Never import `TradingClient`.
- Money and quantities are `Decimal`. Unknown is `None`, never `0`. JSON sends strings and `null`.
- Short positions have negative `qty`. Timestamps are UTC in storage, `America/New_York` for market logic.
- Every signal: target ≥ 2%, reward:risk ≥ 2:1 measured from the worst price in the entry zone.
- Defaults from the spec: risk per trade 0.5%, daily loss limit 1%, phone alert at score ≥ 80, A+ score ≥ 90, Sonnet auto-review at score ≥ 80 capped at 20 a day, alert cap 6 per hour, price > $5, average dollar volume ≥ $20M, paper mode on.
- Defaults chosen here: max 5 trades a day; opening range 15 minutes; intraday entry valid 15 minutes; swing entry valid to the close; swing timeout 5 sessions; backtest slippage 0.05% per side; a setup needs ≥ 100 backtest trades and positive expectancy; live-rate check over the last 30 resolved signals.
- UI tokens and copy rules as in Phase 1. Gains and losses carry `+` or `−`. Signals say LONG or SHORT in words, never by color alone.
- Spec's catalyst layer arrives in Phase 3. Phase 2 scores without it and says so on the card.

## Review Focus

1. **Bad or odd symbols in the universe or holdings** (`ZYNE^`, halted, no bars today): skipped for that symbol only, with the scan continuing. Test in Task 7.
2. **Data stale or a provider down during the session:** no new signals, and open signals stay visible but marked. Test in Task 7.
3. **Restart mid-session:** no duplicate signals, opening range rebuilt from bars, open signals still resolve. Test in Tasks 6 and 7.
4. **Day P&L unknown or an estimate** (true today because of `ZYNE^`): guardrails say so; signals still show, and phone signal alerts stay on only if loss limit status is known. Test in Task 8.
5. **Live volume is IEX but backtests use full-market bars:** relative volume compares like with like on each side, never IEX against SIP. Test in Tasks 1 and 5.

---

### Task 1: Indicators and session levels

**Files:**
- Modify: `backend/mytrader/engine/indicators.py`
- Test: `backend/tests/test_indicators.py`

**Interfaces:**
- Consumes: `Bar` from `models.py`; existing `session_vwap`, `sma`.
- Produces: `ema(closes, n) -> list[Decimal]`, `rsi(closes, n=14) -> Decimal | None`, `atr(bars, n=14) -> Decimal | None`, `relative_volume(today_cum: int, history_same_minute: list[int]) -> Decimal | None`, `opening_range(bars, minutes=15) -> tuple[Decimal, Decimal] | None`, `prior_day_levels(daily: list[Bar]) -> DayLevels(high, low, close) | None`.

- [ ] **Step 1: Write failing tests**

```python
def test_ema_seeds_with_sma_and_weights_recent(): assert ema([D(1),D(2),D(3)], 2)[-1] == D("2.5")
def test_rsi_all_gains_is_100(): assert rsi([D(i) for i in range(1, 17)]) == D("100")
def test_rsi_too_short_is_none(): assert rsi([D(1)] * 14) is None
def test_atr_uses_true_range_across_gaps():
    assert atr([bar(h=10,l=9,c=10), bar(h=12,l=11,c=12)], 1) == D("2")
def test_relative_volume_compares_same_minute(): assert relative_volume(300, [100, 100]) == D("3")
def test_relative_volume_no_history_is_none(): assert relative_volume(300, []) is None
def test_opening_range_needs_the_full_window(): assert opening_range(bars_for_minutes(14)) is None
def test_opening_range_high_low(): assert opening_range(bars_for_minutes(15)) == (D("101"), D("99"))
```

- [ ] **Step 2: Run** `cd backend && .venv/bin/pytest tests/test_indicators.py -v`. Expected: FAIL, import errors.
- [ ] **Step 3: Implement.** Wilder smoothing for RSI and ATR. Regular-session bars only for the opening range, using the XNYS open.
- [ ] **Step 4: Run again.** Expected: PASS.
- [ ] **Step 5: Commit:** `feat: add signal indicators and session levels`

---

### Task 2: Bar cache and universe

**Files:**
- Create: `backend/mytrader/engine/bar_cache.py`, `backend/mytrader/engine/universe.py`, `backend/mytrader/providers/alpaca_assets.py`
- Test: `backend/tests/test_bar_cache.py`, `backend/tests/test_universe.py`

**Interfaces:**
- Consumes: `BarProvider`, `Settings`.
- Produces: `BarCache(root: Path, provider).get(symbols, timeframe, start, end) -> dict[str, list[Bar]]`; `AlpacaAssets(key, secret).list_tradable() -> list[Asset(symbol, shortable, easy_to_borrow)]`, one GET to `/v2/assets?status=active&asset_class=us_equity`; `build_universe(assets, daily_bars, settings) -> list[UniverseMember(symbol, avg_dollar_volume, shortable, easy_to_borrow)]`; `Universe.load()/save()` in a `universe` table.

Bars live in `data/bars/<timeframe>/<symbol>.parquet`. Prices are stored as strings so `Decimal` stays exact. Spec's "Robinhood-tradable" check would need another tool, so the universe uses Alpaca's list, and the signal card says to confirm in Robinhood.

- [ ] **Step 1: Write failing tests**

```python
async def test_cache_fetches_only_missing_range(cache, fake_bars): ...  # second call makes 0 provider calls
async def test_cached_prices_stay_exact(cache): assert bars[0].close == D("142.1234")
def test_universe_filters_price_and_dollar_volume():
    assert [m.symbol for m in build_universe(assets, bars, S)] == ["AAPL"]  # $4 stock and $5M stock excluded
def test_universe_needs_20_days_of_history(): ...  # a new listing is excluded
def test_alpaca_assets_never_imports_trading_client():
    assert "TradingClient" not in Path("mytrader/providers/alpaca_assets.py").read_text()
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement,** adding `pyarrow` to `pyproject.toml`. **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add bar cache and tradable universe`

---

### Task 3: Launch setups

**Files:**
- Create: `backend/mytrader/engine/setups.py`
- Test: `backend/tests/test_setups.py`

**Interfaces:**
- Consumes: Task 1 indicators.
- Produces: `MarketContext(symbol, now, bars_1m, daily, prior: DayLevels, vwap, rvol, atr)`; `Trigger(setup: str, style: Literal["intraday","swing"], side: Literal["long","short"], level: Decimal, stop_ref: Decimal, reasons: list[str])`; `SETUPS: dict[str, Callable[[MarketContext], Trigger | None]]`, keys `orb_long`, `orb_short`, `vwap_reclaim_long`, `vwap_loss_short`, `base_breakout_long`, `base_breakdown_short`.

Rules:
- **ORB:** after the 15-minute range is complete, a 1-minute close beyond the range with rvol ≥ 1.5, on the matching side of VWAP.
- **VWAP reclaim / loss:** at least 3 of the last 10 bars on the other side, then 2 consecutive closes across VWAP, rvol ≥ 1.2.
- **Base breakout / breakdown (daily):** the last 20 sessions' high-low range ≤ 8% of the close, then a close beyond it with volume ≥ 1.5× the 20-day average.

`stop_ref` is the opening range midpoint for ORB, the VWAP for VWAP setups, and the base midpoint for base setups. A setup sees only bars at or before `now`, and each fires once per symbol per session.

- [ ] **Step 1: Write failing tests,** with a hand-built case per setup that fires and one per rule that doesn't:

```python
def test_orb_long_fires_on_close_above_range_with_volume(): assert SETUPS["orb_long"](ctx(close="101.5", rvol="2")).level == D("101")
def test_orb_needs_volume(): assert SETUPS["orb_long"](ctx(close="101.5", rvol="1.2")) is None
def test_orb_not_before_the_range_completes(): ...
def test_orb_long_needs_price_above_vwap(): ...
def test_short_mirror_is_symmetric(): ...  # each short fires on the reflected series of its long
def test_setup_ignores_future_bars():
    assert SETUPS["orb_long"](ctx_with_later_breakout(now=before)) is None
def test_base_breakout_rejects_a_wide_base(): ...
def test_missing_rvol_means_no_trigger(): ...  # None volume never passes
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add launch setups with short mirrors`

---

### Task 4: Risk plan and score

**Files:**
- Create: `backend/mytrader/engine/risk.py`, `backend/mytrader/engine/score.py`, `backend/mytrader/providers/yahoo_facts.py`
- Modify: `backend/mytrader/config.py` (add `signals` section)
- Test: `backend/tests/test_risk.py`, `backend/tests/test_score.py`

**Interfaces:**
- Consumes: `Trigger`, `MarketContext`, `Regime`, `Settings`.
- Produces: `RiskPlan(entry_low, entry_high, stop, target, reward_risk, shares, risk_usd, valid_until, invalidate_price, warnings: list[str])`; `plan_trade(trigger, ctx, equity, facts, settings) -> RiskPlan | None`; `Facts(float_shares, short_pct, next_earnings)`; `YahooFacts.get(symbol) -> Facts` cached daily, every field optional; `Scored(score: int, checklist: list[Check(ok: bool, text: str)])`; `score(trigger, plan, ctx, regime, facts, setup_stats) -> Scored`.

Entry zone: starts at `level` and extends in the trade's direction by the larger of 0.35% of `level` and 0.1 ATR. Worst entry is `entry_high` for longs and `entry_low` for shorts. Stop: `stop_ref` moved 0.1 ATR further from entry. Target: from the worst entry, the farther of 2% and 2× risk. `shares = floor(equity × risk% / risk per share)`. `invalidate_price` is the zone's far edge plus 0.25 ATR.

Refuse (return `None`): reward:risk < 2, target < 2%, price ≤ $5, spread above 0.3%, unknown equity, a swing with earnings inside 5 sessions, a short with the Reg SHO restriction active (down ≥ 10% from prior close, or the same on the prior session). Warn: `Confirm you can borrow before entering` on all shorts; `Confirm it's tradable in Robinhood` on all; short interest ≥ 15% with float under 50M tightens the stop to 0.75× and warns squeeze risk; swing shorts warn overnight gap risk.

Score: 50 base; +15 regime aligned, −15 against; +10 rvol ≥ 3; +10 reward:risk ≥ 2.5; +10 relative strength vs SPY on the trade's side; +5 setup win rate above its backtest; −10 first 5 minutes or 11:30–13:30 ET. Clamp 0–100. Shorts in Trend up need 80 or they're dropped.

- [ ] **Step 1: Write failing tests**

```python
def test_long_plan_matches_worked_example():
    p = plan_trade(long_trigger, ctx, D("50650"), facts, S)   # level 142.10, stop_ref 141.90, ATR 5
    assert (p.entry_high, p.stop, p.target) == (D("142.60"), D("141.40"), D("145.452"))
    assert p.reward_risk.quantize(D("0.1")) == D("2.4") and p.shares == 211
def test_short_plan_measures_from_lowest_entry():
    p = plan_trade(short_trigger, ctx, D("50650"), facts, S)  # level 13.50, stop_ref 13.54, ATR 0.8
    assert (p.entry_low, p.stop, p.target) == (D("13.42"), D("13.62"), D("13.02"))
    assert p.reward_risk == D("2") and p.shares == 1266
def test_refuses_under_two_to_one(): ...
def test_refuses_short_under_ssr_today_and_next_day(): ...
def test_swing_blocked_by_earnings_in_window(): ...
def test_unknown_float_does_not_block_or_tighten(): ...
def test_squeeze_risk_tightens_stop_and_warns(): ...
def test_every_short_warns_to_confirm_borrow(): ...
def test_unknown_equity_returns_none(): ...
def test_score_clamps_and_lists_each_reason(): ...
def test_short_in_uptrend_below_80_is_dropped(): ...
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add risk plan and signal score`

---

### Task 5: Backtester and live gate

**Files:**
- Create: `backend/mytrader/backtest/runner.py`, `backend/mytrader/backtest/stats.py`, `backend/mytrader/backtest/__main__.py`, `backend/mytrader/engine/setup_stats.py`
- Test: `backend/tests/test_backtest.py`

**Interfaces:**
- Consumes: `SETUPS`, `plan_trade`, `BarCache`.
- Produces: `run_backtest(setup: str, symbols, start, end, cache, settings) -> list[TradeResult(entered_at, exit_at, r_multiple, outcome)]`; `summarize(results) -> SetupStats(trades, win_rate, avg_win_r, avg_loss_r, expectancy_r, max_drawdown_r)`; table `setup_stats`; `is_live_allowed(setup) -> bool`; `python -m mytrader.backtest --setup all`.

Replay feeds each setup one bar at a time through the same `MarketContext` builder as live. Entry fills at the next bar's open, plus 0.05% slippage per side. A bar touching both stop and target counts as a stop. Intraday: 12 months on the 100 most liquid universe names. Swing: 2016 onward on the full universe. Bars come from SIP history, and relative volume compares SIP with SIP.

A setup goes live only with ≥ 100 trades and expectancy above 0. Without a stats row it stays off.

- [ ] **Step 1: Write failing tests**

```python
def test_entry_is_next_bar_open_with_slippage(): ...
def test_same_bar_stop_and_target_counts_as_stop(): ...
def test_no_look_ahead_truncated_history_gives_same_early_trades():
    assert run(bars[:500])[:n] == run(bars)[:n]
def test_short_r_multiple_sign(): ...
def test_expectancy_and_drawdown_on_known_list(): ...
def test_gate_needs_100_trades_and_positive_expectancy(): ...
def test_unknown_setup_is_not_allowed(): assert not is_live_allowed("orb_long")
def test_rvol_history_comes_from_the_same_feed(): ...
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add backtester and live gate`

---

### Task 6: Signal store and lifecycle

**Files:**
- Create: `backend/mytrader/engine/signals.py`, `backend/mytrader/engine/tables.py`
- Test: `backend/tests/test_signals.py`

**Interfaces:**
- Consumes: `Trigger`, `RiskPlan`, `Scored`.
- Produces: `Signal` dataclass and `signals` table: id, symbol, setup, style, side, plan fields, score, checklist, created_at, state (`open|expired|target|stop|timeout`), resolved_at, exit_price, r_multiple, paper: bool, action (`null|taken|skipped`), opinion fields. `SignalStore.add(...) -> Signal | None` (None for a duplicate symbol+setup+day), `.open()`, `.today()`, `.resolve_tick(symbol, price, ts)`, `.resolve_bar(bar)`, `.expire(now)`, `.record(style=None, side=None, setup=None, last=30) -> SetupStats`.

Lifecycle: an open signal expires if `valid_until` passes or price crosses `invalidate_price` before entry. After the zone is touched it's active and resolves at stop or target, or at timeout: session close for intraday, 5 sessions for swing. A signal never touched ends `expired` and doesn't count in the record.

- [ ] **Step 1: Write failing tests**

```python
def test_same_symbol_setup_day_is_not_duplicated(): ...
def test_duplicate_survives_restart(engine): ...  # new SignalStore on the same db
def test_expires_at_valid_until_when_untouched(): ...
def test_price_running_past_zone_expires(): ...
def test_long_hits_target(): ...
def test_short_hits_stop_on_a_rise(): ...
def test_intraday_times_out_at_the_close_half_day_too(): ...
def test_swing_times_out_after_5_sessions(): ...
def test_expired_never_counts_in_record(): ...
def test_paper_flag_stored_from_settings(): ...
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add signal store and lifecycle`

---

### Task 7: Scanner funnel

**Files:**
- Create: `backend/mytrader/engine/scanner.py`, `backend/mytrader/engine/engine.py`
- Modify: `backend/mytrader/scheduler.py`, `backend/mytrader/container.py`, `backend/mytrader/providers/alpaca.py`
- Test: `backend/tests/test_scanner.py`, `backend/tests/test_engine.py`

**Interfaces:**
- Consumes: Tasks 2–6, `RegimeService`, `PortfolioService`, `pick_stream_symbols`.
- Produces: `Scanner.nightly() -> list[str]`, `.premarket() -> list[str]`, `.movers() -> list[str]`, `.in_play -> list[str]`, `.live_set(limit=25) -> list[str]`; `SignalEngine.scan(now) -> list[Signal]`; `AlpacaProvider.get_movers() -> list[str]` using the data screener.

Schedule (ET, trading days): nightly at 20:00; pre-market 07:00–09:30 every 15 minutes (gap ≥ 3% either way); 1-minute scan in session; movers every 5 minutes. In play is 50–100 names plus holdings. The stream takes holdings first within the 30-symbol cap, then the top of `live_set`. Each symbol is isolated: its failure is logged and skipped.

`scan` makes no new signals when the portfolio view is stale, Alpaca is down, or a setup isn't live-allowed. A setup whose last 30 resolved signals have negative expectancy is paused the same way, and the Trade tab says so. It rebuilds the opening range from bars after a restart.

- [ ] **Step 1: Write failing tests**

```python
async def test_one_bad_symbol_does_not_stop_the_scan(): ...  # "ZYNE^" raises; others still produce signals
async def test_no_signals_while_stale(): ...
async def test_setup_without_gate_is_skipped(): ...
async def test_setup_losing_over_last_30_is_paused(): ...
async def test_restart_rebuilds_opening_range_and_makes_no_duplicates(): ...
async def test_premarket_keeps_gappers_of_3_percent_either_way(): ...
async def test_holdings_are_always_in_play(): ...
async def test_stream_stays_under_30_with_holdings_first(): ...
async def test_scan_skips_a_holiday(): ...
async def test_scan_overrun_does_not_stack(): ...
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add scanner funnel and signal engine`

---

### Task 8: Guardrails

**Files:**
- Create: `backend/mytrader/engine/guardrails.py`
- Modify: `backend/mytrader/engine/engine.py`, `backend/mytrader/alerts/rules.py`
- Test: `backend/tests/test_guardrails.py`

**Interfaces:**
- Consumes: `GoalsView`, `SignalStore`, `Settings`.
- Produces: `Guard(state: Literal["open","a_plus_only","paused","unknown"], reasons: list[str], trades_today, max_trades, loss_used_usd, loss_limit_usd, streak_losses, time_warning: str | None)`; `evaluate(goals, store, now, settings) -> Guard`.

Rules: loss limit hit, or max trades reached → `paused`, no new signals. Daily goal hit → `a_plus_only`, score ≥ 90 only. Two losses in a row → reason `Take a break`. First 5 minutes and 11:30–13:30 ET add a time warning. Day P&L unknown → `unknown`: signals still show with a visible note, and phone signal alerts stay off. An estimate keeps the rules working on the shown number. A red day never loosens or raises anything. Phone alert at score ≥ 80, through the existing dispatcher, with symbol-free text: `New signal, score 86. Open the dashboard.`

- [ ] **Step 1: Write failing tests**

```python
def test_loss_limit_pauses(): ...
def test_max_trades_pauses_only_taken_signals_count(): ...
def test_goal_hit_allows_only_a_plus(): ...
def test_two_losses_in_a_row_suggests_a_break(): ...
def test_unknown_day_pnl_is_unknown_not_open(): ...
def test_estimate_still_applies_the_loss_limit(): ...
def test_time_warnings_at_boundaries(): ...
async def test_signal_alert_at_80_not_79(): ...
async def test_signal_alert_text_has_no_symbol_or_dollars(): ...
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add trading guardrails and signal alerts`

---

### Task 9: Sonnet second opinion

**Files:**
- Create: `backend/mytrader/ai/opinion.py`
- Modify: `backend/mytrader/config.py`, `.env.example`, `backend/mytrader/engine/engine.py`
- Test: `backend/tests/test_opinion.py`

**Interfaces:**
- Consumes: `AiLedger.record`, `.can_spend`; `Signal`.
- Produces: `Opinion(verdict: Literal["agree","caution","disagree"], reasoning: str)`; `SecondOpinion(client, ledger, settings).review(signal, context) -> Opinion | None`; `opinions_today()`.

Model `claude-sonnet-5-5`, key `ANTHROPIC_API_KEY` in `.env`, prices in `ai.prices` taken from Anthropic's pricing page at build time. Check the claude-api skill for current SDK usage. Auto for score ≥ 80, capped at 20 a day, and on demand. Prompt sends the signal, indicators and regime only: no account numbers, equity or holdings. Structured JSON output; bad output returns `None`. A `paused` ledger, no key, or a failure leaves the signal unchanged. Reviews run off the scan path so they never delay it.

- [ ] **Step 1: Write failing tests**

```python
async def test_review_records_usage_in_the_ledger(): ...
async def test_paused_budget_makes_no_call(): ...
async def test_daily_cap_of_20(): ...
async def test_no_key_returns_none(): ...
async def test_bad_json_returns_none(): ...
async def test_prompt_has_no_account_or_equity(): ...
async def test_slow_review_does_not_block_scan(): ...
def test_record_compares_agreed_and_disagreed(): ...
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add Sonnet second opinion`

---

### Task 10: Execution tracking and paper mode

**Files:**
- Create: `backend/mytrader/engine/fills.py`
- Modify: `backend/mytrader/providers/robinhood_mcp.py`, `backend/mytrader/providers/base.py`, `backend/mytrader/engine/signals.py`, `backend/mytrader/config.py`
- Test: `backend/tests/test_fills.py`

**Interfaces:**
- Consumes: `SignalStore`, `PortfolioProvider`.
- Produces: `Fill(account_id, symbol, side, qty, price, ts)`; `PortfolioProvider.get_fills(day) -> list[Fill]`; `match_fills(signals, fills) -> list[Match(signal_id, fill, slippage_pct)]`; `off_plan(fills, matches) -> list[Fill]`; `SignalStore.set_action(id, action)`; `signals.paper_mode: bool = True`.

Add `get_pnl_trade_history` to `ALLOWED_TOOLS` and update its test. Its response shape is unknown: first extend `spikes/robinhood_connect.py` to capture it, the user runs that once, and synthetic fixtures follow the shape, as in Phase 1. Match by symbol, side and a time window from signal creation to its resolution. Two track records: engine (all signals) and you (taken, real fills). Paper mode labels signals `Practice`, and only the user switches it off, in Settings.

- [ ] **Step 1: Capture the shape:** the user runs the spike; only `_shapes.json` and key names are read.
- [ ] **Step 2: Write failing tests**

```python
def test_fill_matches_by_symbol_side_and_window(): ...
def test_fill_outside_window_is_off_plan(): ...
def test_partial_fills_average_into_one_match(): ...
def test_short_entry_matches_a_sell(): ...
def test_allowlist_has_exactly_five_read_tools(): ...
def test_engine_and_you_records_differ(): ...
def test_paper_mode_defaults_on(): ...
```

- [ ] **Step 3: Run, expect FAIL. Step 4: Implement. Step 5: Run, expect PASS.**
- [ ] **Step 6: Commit:** `feat: add fill matching and paper mode`

---

### Task 11: Signal API

**Files:**
- Modify: `backend/mytrader/api/routes.py`, `backend/mytrader/api/serialize.py`, `backend/mytrader/container.py`
- Test: `backend/tests/test_signal_api.py`

**Interfaces:**
- Produces: `GET /api/signals?state=open|today`, `GET /api/signals/{id}/bars`, `GET /api/in-play`, `GET /api/guard`, `GET /api/record`, `POST /api/signals/{id}/action` body `{"action":"taken"|"skipped"}`, `POST /api/signals/{id}/opinion`. WebSocket adds types `signals`, `guard`, `in_play`. Writes keep the Origin check.

- [ ] **Step 1: Write failing tests**

```python
def test_signal_money_is_string(demo_client): ...
def test_action_rejects_unknown_value(demo_client): ...
def test_action_on_expired_signal_is_409(demo_client): ...
def test_ws_sends_signals_on_connect(demo_client): ...
def test_writes_need_a_local_origin(demo_client): ...
def test_demo_has_long_short_and_swing_signals(demo_client): ...
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement,** with `Container.demo()` seeding sample signals. **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add signal API and live updates`

---

### Task 12: Trade tab

**Files:**
- Create: `frontend/src/pages/Trade.tsx`, `frontend/src/components/SignalList.tsx`, `SignalDetail.tsx`, `PriceChart.tsx`, `GuardBar.tsx`, `InPlay.tsx`, `TrackRecord.tsx`
- Modify: `frontend/src/components/AppShell.tsx`, `frontend/src/api/types.ts`, `frontend/src/api/useLiveState.ts`, `frontend/src/pages/Settings.tsx`
- Test: `frontend/src/pages/Trade.test.tsx`

**Interfaces:**
- Consumes: Task 11 routes.

Follow the Trade board of the visual reference: filters and guard bar, signal list, detail with candlestick SVG showing entry zone, stop, target and VWAP, five plan tiles, checklist chips, Sonnet card, `I took it`, `Skip`, `Learn this setup` left out until Phase 3, in-play list and 30-day record. Show `Practice` while paper mode is on, an expiry countdown, and the note `News check arrives in a later phase`. Settings gets a paper-mode switch with a confirmation. An expired signal disables actions and says why.

- [ ] **Step 1: Write failing tests**

```tsx
test("long and short are named in words", ...)
test("short shows the confirm-borrow warning", ...)
test("practice label while paper mode is on", ...)
test("expired signal has no action buttons", ...)
test("paused guard explains why no new signals appear", ...)
test("unknown guard shows a note, not open", ...)
test("filter by style and side", ...)
test("empty state explains a setup must pass testing first", ...)
```

- [ ] **Step 2: Run** `cd frontend && npm test -- --run`, expect FAIL. **Step 3: Implement. Step 4: Run, expect PASS,** then `npx tsc --noEmit`.
- [ ] **Step 5: Check at 1440 and 375 px** in demo mode: no horizontal page scroll. **Step 6: Commit:** `feat: add Trade tab`

---

### Task 13: First backtest, end-to-end and live paper run

**Files:**
- Create: `backend/tests/test_e2e_signals.py`
- Modify: `README.md`, `docs/superpowers/specs/2026-11-04-mytrader-design.md` (allowlist of five, in §14)

- [ ] **Step 1: Write the e2e test:** replay a recorded session through the real engine with fakes and assert one signal is created, resolved and appears in `/api/record`, with no duplicates after a mid-session restart.
- [ ] **Step 2: Run, expect FAIL, then fix until PASS.**
- [x] **Step 3: Run backtests:** `cd backend && .venv/bin/python -m mytrader.backtest --setup all`. Record each setup's stats in a docs table. **A setup with non-positive expectancy stays off, and that's a valid result: report it plainly.**
- [ ] **Step 4: Run both suites.** Expected: all pass.
- [ ] **Step 5: Commit:** `feat: add signal end-to-end check and backtest results`
- [ ] **Step 6: Live paper run with the user,** for 2–4 weeks. Compare live results with backtests per setup before paper mode goes off.
