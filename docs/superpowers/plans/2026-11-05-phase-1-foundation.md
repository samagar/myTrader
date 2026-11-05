# Phase 1: Foundation, Portfolio and Home Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local app that shows live Robinhood holdings and P&L, 2% goal tracking and a market regime banner, on the foundation later phases build on.

**Architecture:** A FastAPI backend owns providers, portfolio math, goals, regime, alerts and the AI ledger, stores state in SQLite, and pushes updates over a WebSocket. A Vite React dashboard renders Home, Portfolio and Settings. Everything binds to localhost.

**Tech Stack:** Python 3.12, uv, FastAPI, Pydantic Settings, SQLAlchemy 2, APScheduler, `mcp` (official SDK), `alpaca-py`, `yfinance`, `keyring`, `exchange_calendars`, pytest, pytest-asyncio; React 18, TypeScript, Vite, Vitest, Testing Library.

**Spec:** `docs/superpowers/specs/2026-11-04-mytrader-design.md`
**Visual reference:** https://claude.ai/artifact/HT444JmPavo5FJpaPneWVh (Home and Portfolio boards)

## Global Constraints

- **The app never places orders.** No order tool name appears in the code, and the Robinhood client calls only an allowlist of read tools.
- Backend binds to `127.0.0.1` only.
- Secrets live in a git-ignored `.env`; OAuth tokens live in the macOS Keychain via `keyring`.
- All money and share quantities are `decimal.Decimal`, never `float`. JSON sends them as strings.
- Short positions have negative `qty`.
- All timestamps are timezone-aware UTC in storage and `America/New_York` for market logic.
- Defaults: daily goal 2%, weekly 10%, monthly 40%, daily loss limit 1%, alert cap 6 per hour, AI warn at 80%, AI pause at 100%.
- Defaults chosen here, not in the spec: PDT warning below $27,500; stale quotes after 60 seconds in market hours; alert cooldown 30 minutes; monthly AI budget $20.
- UI tokens: ground `#0B0E13`, card `#12171F`, raised `#1A212C`, border `#1E2530`, text `#F2F5F9`, muted `#8FA3BD`, up `#3DDC97`, down `#FF8A7A`, warning `#F5B84B`, accent `#6EA8FE`; Inter for text, Space Grotesk for headings and big numbers, tabular numbers.
- UI copy is sentence case. Gains and losses always carry a `+` or `−` sign, so color is never the only cue.

## Review Focus

1. **A deposit or withdrawal lands mid-day:** it must not count as profit or loss. Day P&L comes from positions and realized P&L, never from equity change. Test in Task 6.
2. **The app is open on a weekend, a holiday or a half day:** no false "data stale" banner, and goals show the last trading day. Tests in Tasks 6, 7 and 10.
3. **A short position:** a falling price is a gain, and market value and exposure stay correct. Test in Task 6.
4. **One source fails while the other works** (Robinhood login expired, or Alpaca has no quote for a symbol): show last-synced data or Robinhood's price, never `$0`. Tests in Tasks 6 and 12.
5. **Restart mid-day, or the same symbol in two accounts:** the day's baseline survives the restart, and positions roll up without double counting. Tests in Task 6.

---

### Task 1: Backend scaffold, config and database

**Files:**
- Create: `backend/pyproject.toml`, `backend/mytrader/__init__.py`, `backend/mytrader/config.py`, `backend/mytrader/db.py`, `backend/mytrader/api/app.py`, `config.example.yaml`, `.env.example`
- Modify: `.gitignore` (add `config.yaml`, `*.db`)
- Test: `backend/tests/test_config.py`, `backend/tests/test_health.py`

**Interfaces:**
- Produces: `load_settings(path: Path | None = None) -> Settings`, with nested `goals`, `risk`, `alerts`, `ai`, `market`, `server`; `make_engine(url: str) -> Engine`; `Base`; `session_scope(engine) -> ContextManager[Session]`; `create_app(settings: Settings) -> FastAPI`. Task 10 extends it to take the service container.

- [ ] **Step 1: Write failing tests**

```python
def test_defaults_match_spec():
    s = load_settings(None)
    assert s.goals.daily_pct == Decimal("2")
    assert s.goals.weekly_pct == Decimal("10")
    assert s.goals.monthly_pct == Decimal("40")
    assert s.risk.daily_loss_limit_pct == Decimal("1")
    assert s.risk.pdt_warn_equity == Decimal("27500")
    assert s.alerts.max_per_hour == 6
    assert s.alerts.cooldown_minutes == 30
    assert s.ai.monthly_budget_usd == Decimal("20")
    assert s.market.stale_after_seconds == 60

def test_yaml_overrides_default(tmp_path):
    p = tmp_path / "config.yaml"; p.write_text("goals:\n  daily_pct: 1.5\n")
    assert load_settings(p).goals.daily_pct == Decimal("1.5")

def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}
```

- [ ] **Step 2: Run** `cd backend && uv run pytest tests/test_config.py tests/test_health.py -v`. Expected: FAIL, import errors.
- [ ] **Step 3: Implement** the files above. Settings read `config.yaml` over defaults, and secrets (`ALPACA_API_KEY`, `ALPACA_API_SECRET`, `NTFY_TOPIC`) from `.env`. The SQLite file defaults to `data/mytrader.db`.
- [ ] **Step 4: Run the same tests.** Expected: PASS.
- [ ] **Step 5: Commit**, including this plan: `git add -A && git commit -m "feat: scaffold backend, config and database"`

---

### Task 2: Domain models, provider interfaces and source status

**Files:**
- Create: `backend/mytrader/models.py`, `backend/mytrader/providers/base.py`, `backend/mytrader/providers/status.py`, `backend/mytrader/providers/fake.py`
- Test: `backend/tests/test_status.py`

**Interfaces:**
- Produces, frozen dataclasses in `models.py`:
  - `AccountSnapshot(account_id: str, equity: Decimal, buying_power: Decimal, as_of: datetime)`
  - `Position(account_id: str, symbol: str, qty: Decimal, avg_cost: Decimal, broker_price: Decimal | None)`
  - `Quote(symbol: str, price: Decimal, prior_close: Decimal, ts: datetime)`
  - `Bar(symbol: str, ts: datetime, open: Decimal, high: Decimal, low: Decimal, close: Decimal, volume: int)`
- Produces, Protocols in `base.py`:
  - `PortfolioProvider`: `async get_accounts() -> list[AccountSnapshot]`, `async get_positions() -> list[Position]`, `async get_realized_pnl(day: date) -> Decimal`
  - `QuoteProvider`: `async get_quotes(symbols: list[str]) -> dict[str, Quote]`, `stream_quotes(symbols: list[str]) -> AsyncIterator[Quote]`
  - `BarProvider`: `async get_bars(symbols: list[str], timeframe: str, start: datetime, end: datetime) -> dict[str, list[Bar]]`
  - Errors: `ProviderError`, `AuthExpired(ProviderError)`
- Produces: `StatusRegistry.ok(name: str)`, `.failed(name: str, error: Exception)`, `.snapshot() -> dict[str, SourceStatus]`, where `SourceStatus(state: Literal["live","down","reauth"], last_ok: datetime | None, detail: str | None)`.
- Produces: `FakePortfolioProvider` and `FakeQuoteProvider`, seeded with lists and able to raise on demand. Later tests and the demo mode use them.

- [ ] **Step 1: Write failing tests**

```python
def test_ok_then_failure_keeps_last_ok():
    r = StatusRegistry(); r.ok("alpaca"); first = r.snapshot()["alpaca"].last_ok
    r.failed("alpaca", ProviderError("boom"))
    s = r.snapshot()["alpaca"]
    assert s.state == "down" and s.last_ok == first

def test_auth_expired_is_reauth():
    r = StatusRegistry(); r.failed("robinhood", AuthExpired("x"))
    assert r.snapshot()["robinhood"].state == "reauth"
```

- [ ] **Step 2: Run** `uv run pytest tests/test_status.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the three modules and the fakes.
- [ ] **Step 4: Run again.** Expected: PASS.
- [ ] **Step 5: Commit:** `git commit -am "feat: add domain models and provider interfaces"` (add new files first).

---

### Task 3: Connection spike, the decision gate

This task produces answers, not product code. **Stop and report to the user when it finishes.** Its results decide whether Task 4 or Task 4B runs.

**Files:**
- Create: `backend/spikes/robinhood_connect.py`, `backend/spikes/alpaca_history.py`, `docs/spikes/2026-phase-1-connections.md`, `backend/tests/fixtures/robinhood/*.json`

- [ ] **Step 1: Check the terms.** Read Robinhood's current Agentic Trading terms and support pages for any limit on custom MCP clients. Quote what applies in the spike doc. If they forbid custom clients, skip Step 2 and take the Task 4B path.
- [ ] **Step 2: Connect.** The user signs in on Robinhood's page in their own browser; the agent never enters credentials. `robinhood_connect.py` uses the `mcp` SDK's streamable HTTP client with its OAuth provider against `https://agent.robinhood.com/mcp/trading`, stores tokens through `keyring`, lists tools, and calls only `get_accounts`, `get_portfolio`, `get_equity_positions`, `get_realized_pnl`.
- [ ] **Step 3: Save redacted fixtures.** Replace every account number and name with `ACCT1`, `ACCT2` before writing to `tests/fixtures/robinhood/`. Run `grep -rE '[0-9]{8,}' backend/tests/fixtures/robinhood`. Expected: no account numbers.
- [ ] **Step 4: Check Alpaca.** `alpaca_history.py` requests `feed="sip"` 1-minute bars for SPY ending 20 minutes ago, and 5-minute-old bars, with free-plan keys. Record which succeed, and confirm the live stream is `iex`. Record the current full-market plan price.
- [ ] **Step 5: Write up** `docs/spikes/2026-phase-1-connections.md`: custom client allowed yes/no, token lifetime, response shapes, rate-limit behavior, SIP history yes/no. Update spec §17. Commit, then report to the user.

---

### Task 4: Robinhood read-only provider (spike passed)

**Files:**
- Create: `backend/mytrader/providers/robinhood_mcp.py`
- Test: `backend/tests/test_robinhood_provider.py`, `backend/tests/test_no_orders.py`

**Interfaces:**
- Consumes: `PortfolioProvider`, `AuthExpired`, Task 3 fixtures.
- Produces: `RobinhoodMcpProvider(session_factory)`, implementing `PortfolioProvider`; `ALLOWED_TOOLS: frozenset[str]`, exactly `get_accounts`, `get_portfolio`, `get_equity_positions`, `get_realized_pnl`; `ToolNotAllowed(Exception)`.

- [ ] **Step 1: Write failing tests**

```python
async def test_parses_positions_from_fixture(provider_from_fixtures):
    positions = await provider_from_fixtures.get_positions()
    assert all(isinstance(p.qty, Decimal) for p in positions)

async def test_tool_outside_allowlist_is_refused(provider_from_fixtures):
    with pytest.raises(ToolNotAllowed):
        await provider_from_fixtures._call("place_equity_order", {})

async def test_401_raises_auth_expired(provider_returning_401):
    with pytest.raises(AuthExpired):
        await provider_returning_401.get_accounts()

def test_no_order_path_in_source():
    src = "\n".join(p.read_text() for p in Path("mytrader").rglob("*.py"))
    assert not re.search(r"(place|submit|cancel)_\w*order", src)
```

The refusal test passes the bad tool name from the test file, so the source scan stays clean.

- [ ] **Step 2: Run** `uv run pytest tests/test_robinhood_provider.py tests/test_no_orders.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Every call goes through `_call(tool: str, args: dict)`, which checks `ALLOWED_TOOLS` first. Map fields using the shapes recorded in the spike doc.
- [ ] **Step 4: Run again.** Expected: PASS.
- [ ] **Step 5: Commit:** `feat: add read-only Robinhood provider`

### Task 4B: CSV import provider (only if the spike failed; otherwise skip)

**Files:** Create `backend/mytrader/providers/csv_import.py`, `backend/tests/test_csv_import.py`, `docs/positions-template.csv`.

**Interfaces:** `CsvPortfolioProvider(path: Path)` implements `PortfolioProvider`. Columns: `account_id,symbol,qty,avg_cost`. Equity and buying power come from a `cash` row (`symbol=CASH`).

- [ ] **Step 1: Write failing tests:** a short row loads with negative `qty`; a malformed row raises `ProviderError` naming the line number; `get_realized_pnl` returns `Decimal("0")`.
- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add CSV portfolio import`. Add a UI note in Task 12 that data is manual.

---

### Task 5: Alpaca provider

**Files:**
- Create: `backend/mytrader/providers/alpaca.py`
- Test: `backend/tests/test_alpaca_provider.py`

**Interfaces:**
- Consumes: `QuoteProvider`, `BarProvider`, `Quote`, `Bar`.
- Produces: `AlpacaProvider(key: str, secret: str, history_feed: Literal["sip","iex"])`; `pick_stream_symbols(holdings: list[str], always: list[str], limit: int = 30) -> tuple[list[str], list[str]]`, returning `(streamed, polled)`.

- [ ] **Step 1: Write failing tests**

```python
def test_always_symbols_win_then_holdings_fill_to_limit():
    holdings = [f"S{i}" for i in range(40)]
    streamed, polled = pick_stream_symbols(holdings, ["SPY", "QQQ"], limit=30)
    assert streamed[:2] == ["SPY", "QQQ"] and len(streamed) == 30
    assert len(polled) == 12 and not set(streamed) & set(polled)

async def test_snapshot_maps_to_quote(alpaca_with_recorded_snapshot):
    q = (await alpaca_with_recorded_snapshot.get_quotes(["SPY"]))["SPY"]
    assert isinstance(q.price, Decimal) and q.prior_close > 0

async def test_unknown_symbol_is_absent_not_error(alpaca_with_recorded_snapshot):
    assert "ZZZZ" not in await alpaca_with_recorded_snapshot.get_quotes(["SPY", "ZZZZ"])
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** with `alpaca-py`: snapshots for quotes, the `iex` feed for the stream, and `history_feed` for bars (from the spike result). The stream reconnects with backoff of 1, 2, 4, up to 30 seconds.
- [ ] **Step 4: Run, expect PASS. Step 5: Commit:** `feat: add Alpaca quotes, bars and stream`

---

### Task 6: Portfolio service and P&L

**Files:**
- Create: `backend/mytrader/portfolio/pnl.py`, `backend/mytrader/portfolio/service.py`, `backend/mytrader/portfolio/tables.py`
- Test: `backend/tests/test_pnl.py`, `backend/tests/test_portfolio_service.py`

**Interfaces:**
- Consumes: providers, `StatusRegistry`, `session_scope`.
- Produces:
  - `position_day_pnl(qty: Decimal, prior_qty: Decimal, price: Decimal, prior_close: Decimal, avg_cost: Decimal) -> Decimal`
  - `PortfolioView(equity, buying_power, day_pnl, day_pnl_pct, realized_today, open_day_pnl, positions: list[PositionView], as_of, synced_at, is_stale: bool)`
  - `PositionView(symbol, qty, market_value, price, day_pnl, total_pnl, accounts: list[str], price_source: Literal["alpaca","broker","none"])`
  - `PortfolioService.sync() -> PortfolioView`, `.view() -> PortfolioView`, `.close_day(day: date) -> None`
  - Tables: `daily_baseline(day, equity, positions_json)`, `holdings_snapshot(ts, payload_json)`, `daily_pnl(day, pnl, pct, equity_start)`

**Day P&L rule:** shares held at the prior close move from `prior_close`. Shares added today move from `avg_cost`. `held = min(|qty|, |prior_qty|)` when signs match, else 0. `day_pnl_pct = day_pnl / baseline equity × 100`.

- [ ] **Step 1: Write failing tests**

```python
def test_long_held_overnight():
    assert position_day_pnl(D("10"), D("10"), D("105"), D("100"), D("90")) == D("50")

def test_short_gains_when_price_falls():
    assert position_day_pnl(D("-10"), D("-10"), D("95"), D("100"), D("120")) == D("50")

def test_opened_today_uses_cost():
    assert position_day_pnl(D("10"), D("0"), D("105"), D("100"), D("102")) == D("30")

def test_added_to_position_splits_basis():
    assert position_day_pnl(D("15"), D("10"), D("105"), D("100"), D("104")) == D("55")

async def test_deposit_is_not_profit(service, fake_portfolio):
    before = await service.sync()
    fake_portfolio.add_cash(D("5000"))
    after = await service.sync()
    assert after.day_pnl == before.day_pnl
    assert after.equity == before.equity + D("5000")

async def test_same_symbol_in_two_accounts_rolls_up(service_two_accounts):
    v = await service_two_accounts.sync()
    aapl = [p for p in v.positions if p.symbol == "AAPL"]
    assert len(aapl) == 1 and aapl[0].qty == D("30") and len(aapl[0].accounts) == 2

async def test_missing_quote_uses_broker_price(service_missing_quote):
    p = (await service_missing_quote.sync()).positions[0]
    assert p.price_source == "broker" and p.price > 0

async def test_robinhood_down_keeps_last_view(service, fake_portfolio):
    good = await service.sync()
    fake_portfolio.fail_with(AuthExpired("x"))
    v = await service.sync()
    assert v.equity == good.equity and v.synced_at == good.synced_at

async def test_baseline_survives_restart(engine, fakes):
    a = PortfolioService(engine, *fakes); await a.sync()
    b = PortfolioService(engine, *fakes); await b.sync()
    assert count_baselines(engine) == 1

async def test_stale_only_during_market_hours(service, saturday_clock):
    assert (await service.sync()).is_stale is False
```

- [ ] **Step 2: Run** `uv run pytest tests/test_pnl.py tests/test_portfolio_service.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Inject a `clock` callable so tests set the time. Use `exchange_calendars` (`XNYS`) for market hours, so holidays and half days are correct. A missing price with no broker price gives `price_source="none"`, and that position is left out of market value rather than valued at $0.
- [ ] **Step 4: Run again.** Expected: PASS.
- [ ] **Step 5: Commit:** `feat: add portfolio service and day P&L`

---

### Task 7: Goals tracker

**Files:**
- Create: `backend/mytrader/portfolio/goals.py`
- Test: `backend/tests/test_goals.py`

**Interfaces:**
- Consumes: `daily_pnl` table, `Settings.goals`, `Settings.risk`.
- Produces:
  - `GoalProgress(name, actual_pct, target_pct, actual_usd, target_usd, progress: Decimal, pace: Literal["ahead","on_track","behind"], trading_day: int, trading_days_total: int)`
  - `GoalsView(today, week, month, goal_hit: bool, loss_limit_hit: bool, loss_limit_used_usd, loss_limit_usd, pdt_warning: bool, calendar: list[DayResult])`
  - `compute_goals(history: list[DayResult], today_pnl: Decimal, equity_start: Decimal, today: date, settings: Settings) -> GoalsView`

Week and month actuals are the simple sum of daily percentages, matching the spec's non-compounded targets. Pace compares actual to `target × days elapsed / days in period`: within ±10% of that figure is `on_track`.

- [ ] **Step 1: Write failing tests**

```python
def test_daily_target_in_dollars():
    g = compute_goals([], D("650"), D("50000"), date(2026,11,5), S)
    assert g.today.target_usd == D("1000") and g.today.actual_pct == D("1.3")

def test_goal_hit_at_exactly_two_percent():
    assert compute_goals([], D("1000"), D("50000"), date(2026,11,5), S).goal_hit

def test_loss_limit_hit_at_one_percent():
    assert compute_goals([], D("-500"), D("50000"), date(2026,11,5), S).loss_limit_hit

def test_red_day_never_raises_next_target():
    g = compute_goals([day(2026,11,4,"-3")], D("0"), D("50000"), date(2026,11,5), S)
    assert g.today.target_pct == D("2")

def test_november_2026_has_20_trading_days():
    g = compute_goals([], D("0"), D("50000"), date(2026,11,5), S)
    assert g.month.trading_days_total == 20 and g.month.trading_day == 4

def test_pace_behind_when_under_expected():
    h = [day(2026,11,d,"1") for d in (2,3,4)]
    assert compute_goals(h, D("500"), D("50000"), date(2026,11,5), S).month.pace == "behind"

def test_pdt_warning_under_27500():
    assert compute_goals([], D("0"), D("27000"), date(2026,11,5), S).pdt_warning

def test_weekend_reports_last_trading_day():
    h = [day(2026,11,6,"1.2")]
    assert compute_goals(h, D("0"), D("50000"), date(2026,11,7), S).today.actual_pct == D("1.2")
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add goals tracker`

---

### Task 8: Market regime banner

**Files:**
- Create: `backend/mytrader/engine/indicators.py`, `backend/mytrader/engine/regime.py`, `backend/mytrader/providers/yahoo.py`
- Test: `backend/tests/test_indicators.py`, `backend/tests/test_regime.py`

**Interfaces:**
- Produces:
  - `session_vwap(bars: list[Bar]) -> Decimal | None`, `sma(closes: list[Decimal], n: int) -> Decimal | None`
  - `IndexState(symbol, price, vwap: Decimal | None, sma20, sma50)`
  - `Regime(label: Literal["Trend up","Trend down","Choppy"], reasons: list[str], vix: Decimal | None, vix_change: Decimal | None, sectors_up: int | None, leaders: list[str], laggards: list[str], partial: bool)`
  - `classify(spy: IndexState, qqq: IndexState, vix: Decimal | None, vix_change: Decimal | None) -> Regime`
  - `RegimeService.refresh() -> Regime`
  - `YahooProvider.get_vix() -> tuple[Decimal, Decimal] | None`, which returns `None` on any failure.

**Rule:** Trend up when SPY and QQQ are both above VWAP, the 20-day and the 50-day. Trend down when both are below all three. Otherwise Choppy. A VIX at or above 25 and rising forces Choppy over Trend up. Outside the session VWAP is `None`, and the rule uses the moving averages alone.

**Phase 1 limits:** breadth is the count of the 11 sector SPDRs (`XLK XLF XLV XLE XLI XLY XLP XLU XLB XLRE XLC`) above prior close, because true advance/decline needs the Phase 2 universe. Economic-event windows arrive with the calendar in Phase 3.

- [ ] **Step 1: Write failing tests**

```python
def test_vwap_weights_by_volume():
    assert session_vwap([bar(10, 100), bar(20, 300)]) == D("17.5")

def test_sma_needs_enough_data():
    assert sma([D("1")] * 19, 20) is None

def test_trend_up():
    assert classify(up("SPY"), up("QQQ"), D("14"), D("-0.4")).label == "Trend up"

def test_split_indexes_are_choppy():
    assert classify(up("SPY"), down("QQQ"), D("14"), D("0")).label == "Choppy"

def test_high_rising_vix_blocks_trend_up():
    assert classify(up("SPY"), up("QQQ"), D("26"), D("2")).label == "Choppy"

def test_no_vix_still_classifies_and_flags_partial():
    r = classify(up("SPY"), up("QQQ"), None, None)
    assert r.label == "Trend up" and r.partial

def test_after_hours_uses_averages_only():
    assert classify(up("SPY", vwap=None), up("QQQ", vwap=None), D("14"), D("0")).label == "Trend up"
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add market regime classification`

---

### Task 9: Alerts and AI usage ledger

**Files:**
- Create: `backend/mytrader/alerts/dispatcher.py`, `backend/mytrader/alerts/channels.py`, `backend/mytrader/ai/ledger.py`
- Test: `backend/tests/test_alerts.py`, `backend/tests/test_ai_ledger.py`

**Interfaces:**
- Produces:
  - `Alert(key: str, title: str, body: str, priority: Literal["normal","critical"])`
  - `AlertDispatcher(channels, settings, clock).send(alert: Alert) -> Literal["sent","capped","cooldown","quiet"]`
  - `DesktopChannel` (`osascript`) and `NtfyChannel` (`https://ntfy.sh/{topic}`), each with `async deliver(alert)`
  - `AiLedger(engine, settings, clock).record(feature: str, model: str, input_tokens: int, output_tokens: int, latency_ms: int) -> Decimal`
  - `.totals() -> AiTotals(today, week, month, by_feature, by_model, budget_usd, budget_used_pct)`
  - `.can_spend() -> Literal["ok","warn","paused"]`

Phase 2 calls `can_spend()` before each AI call, and Phase 1 makes no AI calls. `ai.prices` in config is keyed by model ID with `input_per_mtok` and `output_per_mtok`, filled from Anthropic's pricing page when the first AI feature ships. Tests use their own prices. A model with no price records cost `0` and logs a warning. `critical` alerts (PDT, Robinhood sign-in expired) skip the hourly cap and quiet hours, but keep the cooldown.

- [ ] **Step 1: Write failing tests**

```python
async def test_seventh_alert_in_an_hour_is_capped(dispatcher):
    results = [await dispatcher.send(alert(f"k{i}")) for i in range(7)]
    assert results[:6] == ["sent"] * 6 and results[6] == "capped"

async def test_same_key_within_30_minutes_is_cooldown(dispatcher, clock):
    await dispatcher.send(alert("a")); clock.advance(minutes=29)
    assert await dispatcher.send(alert("a")) == "cooldown"
    clock.advance(minutes=2)
    assert await dispatcher.send(alert("a")) == "sent"

async def test_quiet_hours_cross_midnight(dispatcher_quiet_22_to_7, clock):
    clock.set("23:30")
    assert await dispatcher_quiet_22_to_7.send(alert("a")) == "quiet"

async def test_critical_ignores_quiet_hours(dispatcher_quiet_22_to_7, clock):
    clock.set("23:30")
    assert await dispatcher_quiet_22_to_7.send(alert("a", priority="critical")) == "sent"

async def test_failed_channel_does_not_stop_others(dispatcher_one_broken_channel):
    assert await dispatcher_one_broken_channel.send(alert("a")) == "sent"

def test_cost_from_config_prices(ledger):
    assert ledger.record("lesson", "m1", 1_000_000, 0, 10) == D("3")

def test_budget_states(ledger):
    ledger.record("x", "m1", 5_000_000, 0, 1)   # $15 of $20
    assert ledger.can_spend() == "ok"
    ledger.record("x", "m1", 500_000, 0, 1)     # $16.50 of $20
    assert ledger.can_spend() == "warn"
    ledger.record("x", "m1", 1_200_000, 0, 1)   # $20.10 of $20
    assert ledger.can_spend() == "paused"

def test_unpriced_model_records_zero(ledger):
    assert ledger.record("x", "unknown", 100, 100, 1) == D("0")
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit:** `feat: add alert dispatcher and AI usage ledger`

---

### Task 10: API, WebSocket and scheduler

**Files:**
- Create: `backend/mytrader/container.py`, `backend/mytrader/api/routes.py`, `backend/mytrader/api/ws.py`, `backend/mytrader/scheduler.py`, `backend/mytrader/__main__.py`
- Modify: `backend/mytrader/api/app.py`
- Test: `backend/tests/test_api.py`, `backend/tests/test_scheduler.py`

**Interfaces:**
- Consumes: every service above.
- Produces REST: `GET /api/portfolio`, `GET /api/goals`, `GET /api/regime`, `GET /api/status`, `GET /api/ai/usage`, `GET /api/settings`, `PATCH /api/settings`, `POST /api/robinhood/reconnect`.
- Produces WebSocket `/ws`: JSON `{"type": "portfolio"|"goals"|"regime"|"status", "data": {...}}`, sending the full current state on connect.
- Produces: `Container` holding all services, with `Container.demo()` wiring the fakes; `python -m mytrader [--demo]`.

Jobs in market hours: portfolio sync every 60 seconds, regime every 5 minutes. Daily: `close_day` at 16:05 ET. Quote stream ticks reprice the view and broadcast at most once per second. Alerts fire on goal hit, loss limit, PDT warning, and Robinhood `AuthExpired`.

- [ ] **Step 1: Write failing tests**

```python
def test_portfolio_money_is_string(demo_client):
    assert isinstance(demo_client.get("/api/portfolio").json()["equity"], str)

def test_settings_patch_persists(demo_client):
    demo_client.patch("/api/settings", json={"goals": {"daily_pct": "1.5"}})
    assert demo_client.get("/api/settings").json()["goals"]["daily_pct"] == "1.5"

def test_settings_patch_rejects_negative_goal(demo_client):
    assert demo_client.patch("/api/settings", json={"goals": {"daily_pct": "-1"}}).status_code == 422

def test_ws_sends_state_on_connect(demo_client):
    with demo_client.websocket_connect("/ws") as ws:
        assert {ws.receive_json()["type"] for _ in range(4)} == {"portfolio", "goals", "regime", "status"}

def test_default_host_is_localhost():
    assert load_settings(None).server.host == "127.0.0.1"

async def test_goal_hit_alerts_once(demo_container_at_goal, sent_alerts):
    await demo_container_at_goal.tick(); await demo_container_at_goal.tick()
    assert len([a for a in sent_alerts if a.key == "goal-hit"]) == 1

async def test_jobs_skip_market_holiday(scheduler, thanksgiving_clock, fake_portfolio):
    await scheduler.run_due()
    assert fake_portfolio.sync_calls == 0
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement.** Settings changes write to `config.yaml`. Alert keys for goal, limit and PDT include the date, so each fires once per day.
- [ ] **Step 4: Run, expect PASS.** Then run `uv run python -m mytrader --demo` and `curl -s localhost:8000/api/goals`. Expected: JSON with `today`, `week`, `month`.
- [ ] **Step 5: Commit:** `feat: add API, live updates and scheduler`

---

### Task 11: Frontend shell

**Files:**
- Create: `frontend/` (Vite React TS), `frontend/src/styles/tokens.css`, `frontend/src/api/types.ts`, `frontend/src/api/useLiveState.ts`, `frontend/src/components/AppShell.tsx`, `frontend/src/lib/format.ts`
- Test: `frontend/src/lib/format.test.ts`, `frontend/src/api/useLiveState.test.tsx`

**Interfaces:**
- Consumes: the Task 10 JSON shapes.
- Produces: `useLiveState(): { portfolio, goals, regime, status, connected: boolean }`; `formatMoney(v: string, opts?: { signed?: boolean }): string`; `formatPct(v: string): string`; `<AppShell>` with top bar, tabs (Home, Portfolio, Settings), the source status pill, and the stale and reconnect banners.

Trade, News and Learn stay out of the nav until their phases ship. Money stays a string until formatting.

- [ ] **Step 1: Write failing tests**

```ts
test("signed money uses a true minus", () => {
  expect(formatMoney("-650", { signed: true })).toBe("−$650");
  expect(formatMoney("650", { signed: true })).toBe("+$650");
});
test("large values keep separators", () => expect(formatMoney("50650")).toBe("$50,650"));
test("reconnects after the socket closes", async () => { /* close mock socket, advance timers, expect a second socket */ });
test("shows disconnected rather than old numbers as live", async () => { /* close mock socket, expect connected === false */ });
```

- [ ] **Step 2: Run** `cd frontend && npm test -- --run`. Expected: FAIL.
- [ ] **Step 3: Implement.** Vite proxies `/api` and `/ws` to port 8000. Tokens come from Global Constraints. Fonts load from Google Fonts.
- [ ] **Step 4: Run, expect PASS. Step 5: Commit:** `feat: add dashboard shell and live state hook`

---

### Task 12: Home, Portfolio and Settings tabs

**Files:**
- Create: `frontend/src/pages/Home.tsx`, `frontend/src/pages/Portfolio.tsx`, `frontend/src/pages/Settings.tsx`, `frontend/src/components/RegimeBanner.tsx`, `GoalCard.tsx`, `EquityChart.tsx`, `DayHeatmap.tsx`, `HoldingsTable.tsx`, `AiUsage.tsx`, `SourceStatus.tsx`
- Modify: `backend/mytrader/api/routes.py` (add `GET /api/equity-history?range=1m`)
- Test: `frontend/src/pages/*.test.tsx`

**Interfaces:**
- Consumes: `useLiveState`, `formatMoney`, `formatPct`.
- Layout follows the Home and Portfolio boards of the visual reference, with only the panels Phase 1 can fill:
  - **Home:** regime banner, equity with day P&L and chart, three goal cards, daily heatmap.
  - **Portfolio:** stat row (equity, today, buying power, distance above $25k, realized), holdings table without the stop column.
  - **Settings:** goals and risk form, alert settings, data source status, AI usage with budget.

Morning brief, top signals, tips, stop plans, the P&L-by-style split and harvesting arrive in later phases. Leave those panels out rather than showing placeholders.

- [ ] **Step 1: Write failing tests**

```tsx
test("goal card shows dollars and pace", ...)            // "$650 of $1,000", "On pace"
test("goal hit shows lock-it-in message", ...)           // "Goal hit, lock it in"
test("short rows show the Short label", ...)
test("position with no price shows a dash, not $0", ...) // price_source "none"
test("Robinhood reauth shows a Reconnect button", ...)   // status state "reauth"
test("last-synced time shows when Robinhood is down", ...)
test("empty portfolio shows an invitation to connect", ...)
```

- [ ] **Step 2: Run, expect FAIL. Step 3: Implement. Step 4: Run, expect PASS.**
- [ ] **Step 5: Check at phone width.** Run the demo and view at 375 px: panels stack and the table scrolls inside its own box.
- [ ] **Step 6: Commit:** `feat: add Home, Portfolio and Settings tabs`

---

### Task 13: One-command start and end-to-end check

**Files:**
- Create: `run.sh`, `README.md`, `backend/tests/test_e2e_demo.py`

**Interfaces:** `./run.sh` starts backend and frontend together and stops both on Ctrl-C. `./run.sh --demo` uses fakes, so no accounts are needed.

- [ ] **Step 1: Write the failing test:** boot `Container.demo()`, run three ticks, then assert `/api/portfolio`, `/api/goals`, `/api/regime` and `/api/status` agree: `portfolio.day_pnl == goals.today.actual_usd`.
- [ ] **Step 2: Run, expect FAIL. Step 3: Implement** `run.sh` and the README: setup, keys, Robinhood sign-in, the read-only guarantee.
- [ ] **Step 4: Run everything.** `cd backend && uv run pytest` and `cd frontend && npm test -- --run`. Expected: all pass.
- [ ] **Step 5: Live check with the user, during market hours.** `./run.sh`. Equity, positions and day P&L should match the Robinhood app within normal price delay. Turn Wi-Fi off and on: a stale banner appears and clears.
- [ ] **Step 6: Commit:** `feat: add one-command start and end-to-end check`
