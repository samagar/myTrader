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

## Known limits

- Live prices use Alpaca's free IEX feed, which covers only part of the market. Prices can differ from Robinhood's. Recent history falls back to IEX for the same reason (checked on the free plan on 2026-11-05).
- Some figures are estimates built from those prices, not Robinhood's own numbers.
- Not verified yet: realized P&L after a real sell. The one live check returned empty values, so how it reads on a day with sales is untested until a live sell day. Position pagination for accounts with many positions is also untested.
- Equity, positions and day P&L have not yet been compared against the Robinhood app during market hours.
