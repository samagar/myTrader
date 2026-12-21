# myTrader

A local trading workbench. It reads your Robinhood accounts, finds day-trade and swing ideas, lets you practice them with pretend money, and runs **Autopilot**: Sonnet managing its own pretend $20,000 account, with every decision explained and reviewed so the strategy can improve.

- **Read-only against Robinhood.** The code can call five read tools and refuses everything else. It never places a real order.
- **Practice money only.** Practice and Autopilot are dummy accounts kept inside this app.
- **Local.** Python backend on `127.0.0.1:8000`, React dashboard on `127.0.0.1:5173`. No login, so it is never exposed to the network.

Current version: **v0.1.0** (first version). Latest work is on `main`; day-to-day work happens on a feature branch.

## Quick start on a new machine

Needs macOS for real data (the Robinhood token lives in the Keychain), Python 3.12+ (3.13 used), Node 18+ (20 used) and git. `./run.sh --demo` works anywhere with no keys.

```bash
git clone https://github.com/samagar/myTrader.git
cd myTrader
python3 -m venv backend/.venv
backend/.venv/bin/pip install -e 'backend[dev]'
(cd frontend && npm install)
cp .env.example .env            # add ALPACA_API_KEY / ALPACA_API_SECRET, optionally ANTHROPIC_API_KEY, NTFY_TOPIC
(cd backend && .venv/bin/python -m mytrader.robinhood_login)   # once per machine, opens your browser
./run.sh                        # then open http://localhost:5173
```

Try it first with no accounts: `./run.sh --demo`.

The full walk-through (accounts you need, keeping the folder out of iCloud, always-on at login, troubleshooting) is in **[SETUP.md](SETUP.md)**.

### Moving to another machine: what does not come with git

| Item | Where | What to do |
| --- | --- | --- |
| API keys | `.env` | Recreate from `.env.example` (or copy the file). |
| Settings | `config.yaml` | Optional. Copy it or start from `config.example.yaml`. |
| Robinhood token | macOS Keychain | Cannot be copied. Run the sign-in again. |
| History: practice and Autopilot trades, rules and their log, learnings, post-mortems, watchlist | `data/mytrader.db` | Copy this one file (about 300 MB) to keep your history. Skip it to start fresh. Stop the app first. |
| Price cache | `data/bars*/` | Not needed; it refills itself. |

## Everyday use

```bash
./run.sh                       # backend + dashboard in a terminal, Ctrl-C stops both
./run.sh --demo                # scripted sample data, nothing saved
scripts/launchd.sh install     # optional: run in the background and at login (macOS)
scripts/launchd.sh restart     # after pulling or changing code
scripts/launchd.sh status      # is it up, last log lines (log: ~/Library/Logs/myTrader/app.log)
```

If either port (8000, 5173) is busy, `run.sh` says so and exits. The background service and `./run.sh` use the same ports, so stop one before starting the other.

## What is in the app

Four tabs plus a top bar (clock with market open/closed, trading guard, theme, Accounts, Health).

- **Trade.** Pick a mode: **Auto practice** (Autopilot's account), **Manual practice** (your own pretend account, reset any time) or **Real accounts** (your Robinhood accounts, read only, filtered by account).
  - **Trades** list (open and closed, filters) and **Suggestions** (the morning list: ranked ideas with entry, stop, target and why, a live price and a flag when a pick has already moved, stopped out or hit its target; Long-term picks to buy and hold; a watchlist; a Movers drawer).
  - The **details pane** shows your positions in that stock (as pills, per account), facts, a candle chart with the plan's levels, technicals and headlines, and a practice order with a share count (suggested size risks 1% at the stop). **Open in window** pops the stock into a floating window you can move, resize or minimise to a dock, so you can compare several at once.
- **Strategy.** Three approaches (Opening range plus trend, Swing only, Defensive), a schedule by day, the rule book Autopilot trades by, limits and alerts in dollars, and reports: performance by strategy (with a time span), practice scorecard, track record, latest plan and a daily summary (filter by span and account).
- **Learn.** Daily lessons, your own notes, and the **post-mortem**: every closed Autopilot trade is replayed and tagged (stopped out, never worked, ended green...), with what went wrong, why, what was learned and suggested rule changes. Saving it files the lessons; it changes no rule on its own.
- **News.** Market and per-stock news, ranked, with a badge for stocks you hold that report soon.

An always-available chat (bottom-right, needs `ANTHROPIC_API_KEY`) answers questions about ideas, trades and what you are viewing. It sees symbols and percent moves only, never dollar amounts, shares or account numbers. `/learn ...` saves a note without a key.

## How Autopilot and the learning loop work

1. **Morning list.** Ideas come from yesterday's daily charts plus news and the market regime. Rules make every signal; an AI never does.
2. **Plan (9:15 ET).** Sonnet receives the list, live prices, the account, how earlier trades ended and the **strategy feedback** (lessons filed under today's strategy). It returns trades with stop and target, and positions to close.
3. **Execute (from 9:31 ET).** Code sizes every trade (1% of the account at the stop, at most 35% in one position, never more than cash), fills at live prices and follows stops, targets and the end of the hold with real minute bars. Swings fill at the open. Day trades wait for the opening range and enter on a break in Sonnet's direction, unless **Minutes of opening range to wait** is set to 0 (then they go in at the open on Sonnet's levels).
4. **Review.** Each day writes a result note and a lesson. The post-mortem replays the closed trades and proposes rule changes. You decide what to apply; every change is logged in the rule history and in Learn.

Rules live in the database and are changed on the Strategy tab, each inside safe limits. Strategy stats and the by-strategy report come from the Autopilot account only.

## Configuration

Defaults are in code. To change them copy `config.example.yaml` to `config.yaml` (git-ignored): goals, loss limit, alert limits, AI budget, data feed, ports. Leave the server port at 8000. The server refuses to start unless `server.host` is `127.0.0.1` or `localhost`. Goals, the loss limit and Autopilot's rules can also be changed in the app.

`.env` (git-ignored, secrets only):

```
ALPACA_API_KEY=...          # free plan is fine
ALPACA_API_SECRET=...
ANTHROPIC_API_KEY=...       # optional: chat, signal reviews, Autopilot
NTFY_TOPIC=...              # optional: phone alerts; keep it long and random
```

AI use has a monthly budget (default $20) that warns at 80% and pauses at 100%. The Health menu shows the data sources and the AI cost.

## Checks

Run these before committing:

```bash
cd backend && .venv/bin/pytest              # ~1,290 tests, about a minute
cd frontend && npx tsc --noEmit             # type check
cd frontend && npx vitest run               # 133 tests
```

Backtests (read-only, from `backend/`): `.venv/bin/python -m mytrader.backtest --setup all`. A setup stays off until it passes testing on past data (at least 100 trades, average 0.05R or better, positive in both halves). Results are in [docs/backtests](docs/backtests/); the first run, on 6 November 2026, passed no setup, so one unproven rule runs in Practice only to build a live record.

## Where things are

```
backend/mytrader/
  api/          FastAPI routes (routes.py), serialising, websocket
  engine/       morning list, signals, setups, guardrails, Autopilot (autopilot.py,
                autopilot_rules.py, autopilot_strategy.py), post-mortem, strategy feedback/review
  portfolio/    accounts, positions and day P&L (service.py), practice book (paper.py),
                real trades, goals
  providers/    Robinhood MCP (read only), Alpaca, Yahoo, demo/fake data
  ai/           chat and the AI cost ledger
  scheduler.py  the daily jobs; container.py wires everything together
backend/tests/  pytest
frontend/src/
  pages/        Trade, Strategy, Learn, News
  components/   AppShell, details pane, TickerWindows, charts, Autopilot reports...
  styles/       app.css, tokens.css (theme)
scripts/        launchd.sh (always-on), serve.py
docs/           backtests, spikes, design specs and plans
```

## Safeguards

This app's code can call exactly five Robinhood tools, all reads: `get_accounts`, `get_portfolio`, `get_equity_positions`, `get_realized_pnl` and `get_pnl_trade_history`. That allow-list is the guarantee: any other tool is refused before it is sent. A test that scans the source for order calls is only a backstop.

That is a promise about this code, not about the token. The Robinhood token is **not read-only at the server**: anything holding it could in principle do more than this app does. So:

- Keep the Robinhood Agentic account at $0 and turn on trade approvals in the Robinhood app.
- Know how to disconnect this app in the Robinhood app, and do it if the Mac is lost or shared.
- Keep `NTFY_TOPIC` long and random: anyone who guesses it can read your alerts.
- If iCloud Desktop & Documents is on and this repo sits in one of those folders, `data/` and `.env` sync off the Mac, so keep the repo somewhere else (for example `~/Developer/myTrader`).
- Do not expose ports 8000 or 5173 to a network: there is no login. To use it from another machine, use an SSH tunnel (`ssh -N -L 5173:127.0.0.1:5173 user@your-mac`) or a private network such as Tailscale.

`.venv/bin/python -m mytrader.robinhood_login --forget` (from `backend/`) removes the stored tokens on this Mac only; disconnect in the Robinhood app to revoke them.

## Known limits

- Live prices use Alpaca's free IEX feed, which covers only part of the market, so prices can differ from Robinhood's. Some figures are estimates built from those prices.
- Realized P&L after a real sell, and position pagination for accounts with many positions, are untested against live data. Equity, positions and day P&L have not been compared with the Robinhood app during market hours.
- The sample of Autopilot trades is small (a few dozen), so results are leads, not proof.
- On a closed day, per-account "today" is last session's move split by shares.

## Where things stand and what is next

Results so far (Autopilot, mid December 2026): about breakeven overall. Swing shorts are the only clearly good group; day trades and longs in a downtrend lost. Autopilot is scheduled Swing only.

Ideas not built yet:

- **Header guard "Trades x of 5"** never rises because the new UI has no "I took it" button. Decide: count real trades from Robinhood's trade history, or drop that part of the guard.
- Practice order for a Long-term pick uses a generic swing stop and target, not the pick's own entry zone and re-check level.
- Recompute a morning pick's stop and target from the live price (they are planned from the last close).
- Before-and-after tracking for each rule change, so the effect of a lesson or rule shows up in the app.
- Re-run the post-mortem (last full run 19 Nov) and decide on its suggestions (day-trade stall exit, gap-down threshold).
- A "1D" tag on the percent shown in the details header.
- Cap long lists with "Show 10 more"; group trade reviews by day.
- Optional access from other devices, behind a password.

## Working on it

- Branch off `main`, keep changes small, run the checks above, commit with a message that says what changed and why.
- [CLAUDE.md](CLAUDE.md) holds the working agreements for Claude Code sessions (it is read automatically), so a new account or machine starts with the same context.
- Docs: [SETUP.md](SETUP.md), [docs/backtests](docs/backtests/), [docs/spikes](docs/spikes/), design notes in [docs/superpowers](docs/superpowers/).
