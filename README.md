# myTrader

A local dashboard for watching your Robinhood account: equity, positions, day P&L, goal progress and market regime, with live prices from Alpaca. It runs on your Mac only, binds to `127.0.0.1`, and never places orders.

## Setup

Needs Python 3.13 and Node.

```
python3 -m venv backend/.venv
backend/.venv/bin/pip install -e 'backend[dev]'
(cd frontend && npm install)
```

Copy `.env.example` to `.env` and fill in your Alpaca keys (free plan is fine):

```
ALPACA_API_KEY=...
ALPACA_API_SECRET=...
NTFY_TOPIC=...      # optional, for phone alerts
```

First Robinhood sign-in (opens your browser; the token goes in the macOS Keychain). Run it from `backend/`:

```
cd backend
.venv/bin/python -m mytrader.robinhood_login
```

## Run

```
./run.sh          # real data
./run.sh --demo   # scripted sample data: no keys, no network, nothing saved
```

Then open http://localhost:5173. Ctrl-C stops both the backend (port 8000) and the dashboard (port 5173). If either port is busy, `./run.sh` says so and exits.

## Config

Defaults live in code. To change them, copy `config.example.yaml` to `config.yaml` (git-ignored): goals, loss limit, alert limits, AI budget, data feed, server port and the Robinhood sign-in callback port. Don't change the server port if you start the app with `./run.sh`: the script and the dashboard's proxy expect 8000. Goals can also be changed on the Settings tab. The server refuses to start unless `server.host` is `127.0.0.1` or `localhost`.

## Read-only and your safeguards

This app's code can call exactly four Robinhood tools: `get_accounts`, `get_portfolio`, `get_equity_positions` and `get_realized_pnl`. That allow-list is the guarantee: any other tool is refused before it is sent. A test that scans the source for order calls is only a backstop.

That is a promise about this code, not about the token. The Robinhood token is **not read-only at the server**: anything holding it could in principle do more than this app does. So:

- Keep the Robinhood Agentic account at $0.
- Turn on trade approvals in the Robinhood app.
- Know how to disconnect this app in the Robinhood app, and do that if the Mac is lost or shared.
- Keep `NTFY_TOPIC` long and random: anyone who guesses it can read your alerts, which share day percent moves and the near-$25k warning.
- If iCloud Desktop & Documents is on and this repo sits in one of those folders, `data/` and `.env` sync off the Mac, so keep the repo somewhere else.

`.venv/bin/python -m mytrader.robinhood_login --forget` (from `backend/`) removes the stored tokens on this Mac only. It does not revoke anything at Robinhood; disconnect in the Robinhood app for that.

## Trade tab and backtests

The Trade tab shows rule-based signals with a risk plan. Rules make every signal; an AI never does.

A setup stays off until it passes testing on past data: at least 100 trades, an average result of
0.05R or better, and a positive result in both halves of the test. Tests use the same entry rules
and slippage as the live record. They run on names that are liquid today, so they lean a little
optimistic, most of all for swing longs. Run the tests, which only read market data, from `backend/`:

```bash
.venv/bin/python -m mytrader.backtest --setup all
```

The first run, on 6 November 2026, passed no setup. One unproven rule runs in Practice mode only, to
build a live record: opening range longs on a gap of 3% or more, with a score of 80 or above.
See [the results](docs/backtests/2026-11-06-first-run.md) and [the retest with live filters](docs/backtests/2026-11-07-live-filters.md).

- **Paper mode is on by default.** Signals are labelled Practice. Only you can turn it off, in
  Settings, and it's worth comparing 2 to 4 weeks of live results with the backtests first.
- **Second opinions are optional.** Add `ANTHROPIC_API_KEY` to `.env` for Sonnet reviews of signals
  scoring 80 or more, up to 20 a day. They send market facts only, never account numbers, equity or
  position size, and every call shows in Settings under AI usage.
- **The chat in the bottom-right corner** (needs `ANTHROPIC_API_KEY`) answers questions about today's ideas,
  your practice trades, what you have learned, the stock you are looking at, or anything else. It sees your
  practice trades (pretend money) and your open positions as symbol, direction and percent move only: never
  dollar amounts, share counts or account numbers. Ask it to "record a learning: ..." (or type `/learn ...`,
  which works without a key) and the note appears in Learn, under Learning, where you can delete it. Saving a
  note is the only thing it can do.
- **Real fills aren't matched yet.** "I took it" records your choice. Matching your actual fills
  needs Robinhood's trade history, which is one more read tool and a one-time capture:
  `.venv/bin/python -m spikes.capture_fills`.
- **The news check arrives in a later phase**, so signals don't consider news yet.

## Known limits

- Live prices use Alpaca's free IEX feed, which covers only part of the market. Prices can differ from Robinhood's. Recent history falls back to IEX for the same reason (checked on the free plan on 2026-11-05).
- Some figures are estimates built from those prices, not Robinhood's own numbers.
- Not verified yet: realized P&L after a real sell. The one live check returned empty values, so how it reads on a day with sales is untested until a live sell day. Position pagination for accounts with many positions is also untested.
- Equity, positions and day P&L have not yet been compared against the Robinhood app during market hours.


## Autopilot (practice only)

The **Autopilot** tab runs a separate pretend $20,000 account that Sonnet manages. At 9:15 ET on each market day it receives the morning list, live prices, the account and how earlier trades ended, and returns a plan (new trades with stop and target, positions to close). Code sizes every trade (1% of the account at the stop, at most 35% of the account in one position, never more than the cash), fills at live prices from 9:31, and follows stops, targets and day-end closes with real minute bars. Every decision, with Sonnet's reason, is kept on the page. It needs `ANTHROPIC_API_KEY`, uses the same monthly AI budget, and never touches Robinhood. Swings fill at 9:31. Day trades wait for the 9:30 to 9:40 opening range and enter only on a break in the direction Sonnet bet on (a break the other way is ignored), and a long day trade is skipped on a stock gapping down 2% or more while the market gaps down. The **Post-mortem** button (after the close) replays every closed trade and shows what did not go well, why, what was learned and suggested changes. Save it to Learnings or don't; it changes no rule. The rules Autopilot trades by are listed on the page and kept in the database (range minutes, target multiple, gap rule, risk per trade and so on, each within safe limits); a change is made on request, logged and noted in Learn. Pause or reset it from the tab.
