# myTrader — Design Spec

**Date:** 2026-11-04
**Status:** Draft for review
**Owner:** Sandeep Magar

## 1. Purpose

A personal, local trading assistant. It connects to the user's Robinhood accounts, shows portfolio performance live, scans the US market for intraday and swing setups targeting a ≥2% move (long and short), helps manage stop-losses and tax-loss harvesting, and teaches trading on request.

**The app recommends; the user acts.** It never places orders.

### Goals

- Primary goal: **2% of account per day** (configurable), with derived weekly (~10%) and monthly (~40%, non-compounded) targets.
- Every signal targets a **≥2% move** with a defined stop and reward:risk ≥ 2:1.
- Measurable trust: every signal, setup, daily bias and AI opinion is scored against real outcomes.

### Non-goals

- Automated order placement (order tools are not imported or wrapped anywhere).
- Hosting / multi-user. Runs on the user's Mac on localhost only.
- Options trading signals (options data is used only as an input, e.g. implied volatility).
- Non-Robinhood brokers (provider interface allows adding later).

### User context

- Robinhood account > $25k with margin; PDT limit does not apply. App warns if equity approaches $25k.
- Short selling is available.
- Intermediate trading experience.

## 2. Architecture

**Approach A: Python engine + React dashboard**, all local, single command to start.

```
┌─────────────── React dashboard (Vite + TypeScript) ───────────────┐
│  Home · Trade · Portfolio · News · Learn · Settings                │
└───────────────────────────────┬────────────────────────────────────┘
                                │ REST + WebSocket (localhost)
┌───────────────────── Python backend (FastAPI) ────────────────────┐
│ providers/   Robinhood MCP (read-only) · Alpaca · Finnhub ·        │
│              Yahoo (yfinance) · SEC EDGAR — common interfaces      │
│ scanner/     universe → in-play → live set                         │
│ engine/      regime · indicators · setups · catalyst · risk · score│
│ backtest/    replay setups on history → stats                      │
│ portfolio/   P&L, goals, stop manager, tax-loss + wash-sale        │
│ news/        ingest, dedupe, scripted classify                     │
│ briefs/      scripted morning / EOD / weekend briefs               │
│ ai/          Sonnet calls + usage ledger + budget guard            │
│ learn/       curriculum, on-request lessons, quiz bank             │
│ scheduler/   APScheduler jobs                                      │
│ alerts/      desktop notifications + phone push (ntfy/Pushover)    │
└───────────────────────────────┬────────────────────────────────────┘
                   SQLite + Parquet bar cache (local files)
```

Each module exposes a small interface and is testable on its own. Providers implement typed interfaces (`QuoteProvider`, `BarProvider`, `NewsProvider`, `PortfolioProvider`, `FundamentalsProvider`) so any source can be swapped or upgraded via config.

## 3. Data sources

| Source | Use | Notes |
|---|---|---|
| **Robinhood Trading MCP** (`https://agent.robinhood.com/mcp/trading`) | Accounts, positions, portfolio value, buying power, **tax lots**, realized P&L, trade history; backup quotes/historicals/fundamentals | OAuth sign-in on Robinhood's page. **Read tools only.** No borrow-availability tool. Custom-client access to be verified (Phase 1 spike); fallback is CSV import. |
| **Alpaca (free Basic)** | Real-time IEX quotes/bars via WebSocket (≤30 symbols), REST bars (200 calls/min, multi-symbol), history since 2016, movers/most-actives screener, **Alpaca News** (Benzinga, streaming) | IEX ≈ single venue: live volume measured relative to the stock's own IEX history. **Backtests use consolidated (SIP) historical bars**, which the free plan is expected to allow for data older than 15 minutes (verify in Phase 1). Upgrade path to full-market (SIP) feed is a config change; price to be confirmed before upgrading. |
| **Finnhub (free)** | Company & market news, news sentiment where available, earnings calendar | ~60 calls/min. |
| **Yahoo (yfinance)** | Float, short interest, sector, market cap, analyst ratings, earnings dates, options chain/IV, backup daily history, RSS news | Unofficial; cached daily; failures degrade gracefully. |
| **SEC EDGAR** | 8-K filings, Form 4 insider transactions | Free, official. |
| **Economic calendar** | FOMC, CPI, jobs report, etc. | From official published schedules (Fed, BLS), maintained as data file. |

Rejected: Twelve Data (8 credits/min too low), Alpha Vantage (25 req/day too low).

## 4. Signal engine (main feature)

All signal logic is **scripted, deterministic rules**. AI never generates signals.

### 4.1 Layers

1. **Market regime:** SPY/QQQ vs VWAP and 20/50-day MAs, VIX level/direction, advance/decline breadth, sector strength, economic-event windows. Output: `Trend Up | Trend Down | Choppy` banner plus a score modifier (counter-trend signals penalized; shorts in strong uptrend need a higher score).
2. **Indicators (per symbol):**
   - Trend: VWAP, EMA 9/20/50/200
   - Momentum: RSI, MACD
   - Volatility: ATR, Bollinger Bands
   - Volume: relative volume (RVOL), OBV
   - Levels: prior-day H/L/C, pre-market H/L, opening range, pivot support/resistance
   - Relative strength vs SPY and sector ETF
3. **Setups** (each a named rule set, individually enable/disable):

   | Style | Long | Short |
   |---|---|---|
   | Intraday | Opening Range Breakout, Gap-and-Go, VWAP reclaim/bounce, pullback to 9/20 EMA in trend | Opening-range / VWAP breakdown, gap fade (no catalyst), failed breakout, rejection at falling 9/20 EMA |
   | Swing (1–5 days) | Base breakout on volume, pullback to 20/50-day MA in uptrend, oversold bounce at support, post-earnings drift (beat) | Base breakdown, failed bounce at falling 20/50-day MA, post-earnings drift (miss) |

   **Launch set (Phase 2):** Opening Range Breakout, VWAP reclaim, and base breakout, each with its short mirror (6 rule sets). The remaining setups are added one at a time, each only after it passes the backtest gate, and only once the launch set has a live track record.

4. **Catalyst check:** links scripted-classified news (§6) to the symbol. Catalyst-backed moves score higher; swing signals blocked if earnings fall inside the hold window (overridable).
5. **Risk plan (required on every signal):**
   - **Entry zone** (not a single price), stop (ATR- or structure-based), target ≥ 2%, reward:risk ≥ 2:1 measured from the worst price in the zone
   - **Valid until:** a time and a price. The signal auto-expires if either passes, since orders are placed manually with delay
   - Position size from risk-per-trade setting (default 0.5–1% of account)
   - Liquidity filter: price > $5, average dollar volume ≥ $20M, spread check
   - **Short-only checks:** Reg SHO short-sale restriction (stock down ≥10%) detection, squeeze risk (high short interest + low float → lower score, tighter stop), overnight gap flag for swing shorts, "confirm borrow availability" notice
6. **Score (0–100)** with a reasons checklist (e.g. "✅ above VWAP ✅ RVOL 3.1× ⚠️ choppy regime"). Tags: `INTRADAY|SWING`, `LONG|SHORT`.

### 4.2 Sonnet second opinion

- Runs automatically only for signals scoring ≥ 80, capped per day (default 20). Other signals have an "Ask Sonnet" button.
- Input: the signal, indicators, regime, catalyst. Output: agree / caution / disagree plus reasoning.
- Outcome tracking compares Sonnet-agreed vs Sonnet-disagreed signals so the user can judge whether it adds value.

### 4.3 Guardrails

- Daily loss limit (default 1%), after which signals pause for the day.
- Max trades per day (configurable).
- On reaching the daily goal: "Goal hit, lock it in", and only A+ signals (score ≥ 90) shown afterwards.
- After 2 consecutive losses: suggest a break.
- Time-of-day warnings: first 5 minutes, midday chop.
- No catch-up mode: a red day never raises the next day's target.
- PDT warning if equity approaches $25k.

**Alert hygiene:** phone alerts capped per hour (default 6), no repeat alert for the same symbol and setup within a cooldown, configurable quiet hours. Signals below the alert threshold appear only on the dashboard.

### 4.4 Track record and backtesting

- Each setup is backtested on Alpaca history (2016+) with slippage and no look-ahead. Stats: win rate, average win/loss, expectancy, max drawdown.
- **A setup cannot emit live signals until its backtest expectancy is positive.**
- Every live signal is logged and auto-resolved (`target | stop | timeout`). Recent underperformance lowers a setup's score weight or disables it.
- Stats are split by style, side and setup.

### 4.5 Execution tracking

- Each signal has **"I took it" / "Skip"** actions.
- Fills are **auto-matched** from Robinhood trade history (`get_pnl_trade_history`) to signals by symbol, side and time window, recording actual entry/exit prices and slippage vs the signal.
- This yields two track records: the **engine** (all signals) and **you** (signals taken, with real fills). Goals and P&L use real fills; trades with no matching signal are tagged "off-plan".

### 4.6 Paper mode

- **On by default.** Signals are tracked and resolved but labelled "practice".
- After 2–4 weeks the app shows live-vs-backtest results per setup. The user switches to real mode manually; it is never switched automatically.

## 5. Candidate discovery (funnel)

```
~8,000 US stocks
  │ Nightly: price > $5, avg $ volume ≥ $20M, Robinhood-tradable
  ▼
~1,500 universe
  │ Nightly daily-bar scan → swing candidates + next-day watchlist
  │ Pre-market (7:00–9:30 ET): gappers ±3%, pre-market volume, catalysts
  ▼
~50–100 in play  (+ holdings + user watchlist, always)
  │ Every 1 min: multi-symbol 1-min bars → setup rules
  │ Every 5 min: Alpaca movers/most-actives → add new movers
  ▼
Top ~25 streamed live (WebSocket, 30-symbol cap)
  │ Trigger + score ≥ threshold
  ▼
Signal on Trade tab → phone alert if score ≥ 80
```

## 6. News

### 6.1 Pipeline (fully scripted, no AI)

1. Ingest from Alpaca News (stream), Finnhub, Yahoo RSS, SEC EDGAR.
2. Dedupe by normalized headline and URL similarity.
3. Ticker tagging: provider tags, plus SEC company mapping.
4. **Catalyst type** by keyword/regex rules: earnings, analyst, FDA/biotech, M&A, offering/dilution, legal, guidance, insider; SEC form type maps directly.
5. **Sentiment:** Loughran-McDonald finance lexicon, plus Finnhub sentiment where available.
6. **Impact:** type × price/volume reaction × relevance (holding/watchlist).

### 6.2 Two separate surfaces

- **Trade tab:** only news linked to a signal or holding, shown alongside it.
- **News tab (personal reading):** category feeds starting with financial (Markets, Economy & Fed, Earnings, Tech/Companies, Crypto). Read/save state. Categories are data-driven so non-financial feeds can be added later without redesign.

Alert on high-impact news for holdings.

## 7. Briefs and analysis

| Item | When | How |
|---|---|---|
| Morning brief | ~8:30 AM ET, pushed | **Scripted template:** futures, global markets, oil/yields/dollar, econ events, earnings today, sector strength, SPY/QQQ levels, daily bias + confidence + invalidation |
| End-of-day recap | After 4 PM ET | Scripted: movers and why, signal results, tomorrow's watch list |
| Weekend outlook | Weekend | Scripted: week-ahead calendar, earnings, trend picture |
| Weekly / monthly analysis | End of week / month | Scripted stats, then **Sonnet** narrative review and suggestions |

The daily bias is scored the next day and its accuracy is shown.

## 8. Portfolio, goals, stops, tax

- **Portfolio:** live holdings across Robinhood accounts, P&L (realized/unrealized; intraday vs swing; long vs short), allocation, last-synced timestamp.
- **Goals tracker:** daily 2% / weekly / monthly targets (% and $), progress bars, calendar heatmap, pace check, monthly reality check (actual average vs target).
- **Stop-loss manager:** suggested stop per position (ATR/structure), trailing-stop suggestions, alerts to tighten or when hit.
- **Tax-loss harvesting:** uses Robinhood tax lots. Finds lots at a loss, estimates tax impact, suggests a similar-but-not-substantially-identical replacement, and tracks the 30-day wash-sale window, including conflicts created by day trading the same ticker. **Advisory only in v1:** it warns ("this may trigger a wash sale") and does not act as the tax record. Robinhood's tax lots and 1099 remain authoritative.

## 9. Learn

- Placement quiz (~10 questions) on first use to skip mastered topics. Starts at intermediate level.
- **Curriculum is a fixed scripted outline:** levels and volume refresher → each engine setup → risk and sizing → psychology → shorting and squeeze risk → options data as signal → tax rules → evaluating a track record.
- **Lessons generated by Sonnet only on request**, cached so re-reads are free. Lessons may use a real setup from today's market or the user's own trades.
- Quizzes come from a scripted question bank. Progress is tracked.
- Daily tip: scripted, rotated from a tip bank, shown on Home.
- "Learn this setup" link on every signal.

## 10. AI usage

| Use | Model | Trigger |
|---|---|---|
| Signal second opinion | Sonnet (`claude-sonnet-5-5`) | Auto for score ≥ 80 (daily cap) or on click |
| Weekly / monthly analysis | Sonnet | Scheduled weekly/monthly |
| Lessons | Sonnet | On request, cached |

Everything else is scripted.

**AI Usage page (Settings) plus header cost badge:**
- Logs every call: feature, model, input/output tokens, cost, latency, timestamp.
- Totals today / week / month, by feature and by model.
- Monthly budget cap: warn at 80%; at 100% AI features pause while scripted features continue.
- Model prices are kept in config.

## 11. Dashboard tabs

| Tab | Contents |
|---|---|
| Home | Regime banner, morning brief / EOD recap, goals progress, portfolio snapshot, daily tip |
| Trade | Live signals (filters: style, side, score), in-play list, track record, linked news, Sonnet opinions |
| Portfolio | Holdings, P&L breakdown, goals detail and heatmap, stop manager, tax-loss harvesting |
| News | Personal reading feed by category |
| Learn | Curriculum, on-request lesson, quizzes, progress |
| Settings | Risk, goals, setups, alerts, data source status, AI Usage, budget |

## 12. Data storage

- **SQLite:** signals and outcomes, Sonnet opinions, holdings snapshots, daily P&L/goals, tax lots and wash-sale ledger, news items, cached lessons, quiz results, AI usage ledger, settings overrides.
- **Parquet:** cached historical bars, to avoid re-fetching.
- **Config file:** risk per trade, goals, enabled setups, thresholds, alert channels, AI budget, model prices.

## 13. Error handling

- Provider failure: degrade gracefully. A data-source status panel shows live/down sources, and affected signals are flagged.
- Stream disconnect: auto-reconnect. Signals pause behind a "data stale" banner until prices are fresh again.
- Robinhood auth expiry: "Reconnect" banner. Portfolio shows the last-synced time.
- AI failure or budget exhausted: signals continue without the second opinion.

## 14. Security

- No order placement code path exists.
- The Robinhood token is not read-only at the server: it can reach order tools. Read-only is enforced by this app's tool allowlist. The user's safeguards are keeping the Agentic account at $0, turning on trade approvals, and knowing how to disconnect in the Robinhood app.
- Secrets live in the macOS Keychain or a git-ignored `.env`. OAuth tokens are stored locally.
- Backend binds to localhost only.

## 15. Testing

- Indicators tested against reference values. Setups tested against recorded example days, with explicit no-look-ahead tests.
- Exhaustive edge-case tests for position sizing, P&L, goals math and wash-sale logic, including short-side cases.
- Session replay harness with recorded market data, so the full pipeline can be tested outside market hours.
- Backtest gate (§4.4) before any setup goes live.

## 16. Build phases

Each phase gets its own implementation plan.

1. **Foundation + Portfolio + Home:** project scaffold (own git repo), provider interfaces, **Robinhood MCP connection spike** (fallback: CSV import), Alpaca connection including the SIP-history check, live holdings/P&L, goals tracker, regime banner, settings, alerts plumbing, AI usage ledger.
2. **Signal engine:** universe/funnel, indicators, the launch set of 3 setups plus short mirrors, risk plan (entry zone, valid-until), scoring, backtester and gate, Trade tab, alerts with hygiene rules, Sonnet second opinion, guardrails, execution tracking, paper mode.
3. **News + briefs + Learn:** news pipeline and News tab, catalyst linkage, scripted briefs, weekly/monthly Sonnet analysis, curriculum, on-request lessons, quizzes.
4. **Stops + tax-loss harvesting:** stop manager, trailing suggestions, tax-lot harvesting, wash-sale ledger.

**Model guidance for building:** Opus for spec/plans, the signal engine, backtester, money/tax math and phase reviews. Sonnet acceptable for UI and plumbing in Phases 3–4.

## 17. Open items

- Confirm a custom MCP client may connect to Robinhood's Trading MCP (Phase 1 spike). Terms read 2026-11-05: no stated limit, localhost clients named. Live connection test passed. Caveat: for platforms it does not list, Robinhood's overview says "please contact support", and that has not been done. See docs/spikes/2026-phase-1-connections.md.
- RESOLVED 2026-11-05: the Alpaca free plan serves SIP historical bars older than 15 minutes (20 minutes old works, 5 minutes old is refused); newer bars come from IEX. The SIP live stream is refused, IEX works. See docs/spikes/2026-phase-1-connections.md section 6.
- RESOLVED 2026-11-05: the Alpaca full-market plan is Algo Trader Plus at $99/month (alpaca.markets/data).
- Confirm whether Alpaca News and Finnhub free tiers cover the needed volume once running.
