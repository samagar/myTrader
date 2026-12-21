# Setting up myTrader on a new machine

myTrader is a local dashboard: a Python backend (FastAPI, port 8000) and a React frontend (Vite, port 5173). It reads your Robinhood accounts, gives day-trade and swing ideas, and never places orders. Everything runs on your own computer and binds to `127.0.0.1`.

## 1. What you need

- **macOS.** The Robinhood sign-in stores its token in the macOS Keychain, so a Mac is required for real data. (`./run.sh --demo` works anywhere, with sample data.)
- **Python 3.12 or newer** (3.13 is what this was built on).
- **Node 18 or newer** and npm.
- **Git.**
- Accounts and keys:
  - A **Robinhood** account with the Trading MCP / agentic access enabled (the sign-in below walks you through it).
  - A free **Alpaca** account for market data keys (`ALPACA_API_KEY`, `ALPACA_API_SECRET`). The free plan is fine.
  - Optional: an **Anthropic API key** for the always-on chat (bottom-right corner), signal second opinions and the **Autopilot** tab (Sonnet trading its own pretend $20k). Without it the chat still saves `/learn ...` notes, and Autopilot waits.
  - Optional: an **ntfy** topic name for phone alerts.

## 2. Get the code

```bash
git clone https://github.com/samagar/myTrader.git
cd myTrader
# main has the latest released work (v0.1.0). Check out a feature branch if you are continuing one.
```

**Keep the folder outside `~/Documents`, `~/Desktop` and iCloud-synced folders if you can** (the project can also live in Documents if you grant Full Disk Access, see section 10). macOS blocks background jobs from reading Documents, and iCloud would sync your `.env` and database off the machine. `~/Developer/myTrader` is a good place.

## 3. Install

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -e 'backend[dev]'
(cd frontend && npm install)
```

## 4. Secrets and settings

Copy the example file and fill it in. `.env` is git-ignored and never leaves the machine.

```bash
cp .env.example .env
```

```
ALPACA_API_KEY=...
ALPACA_API_SECRET=...
ANTHROPIC_API_KEY=...     # optional: the chat in the corner and signal reviews
NTFY_TOPIC=...            # optional: phone alerts; keep it long and random
```

Optional tuning (goals, loss limit, AI budget, ports) goes in `config.yaml`, also git-ignored:

```bash
cp config.example.yaml config.yaml
```

Leave the server port at 8000. `run.sh` and the dashboard proxy expect it.

## 5. Sign in to Robinhood (once per machine)

```bash
cd backend
.venv/bin/python -m mytrader.robinhood_login
```

It opens your browser, shows the permissions it asks for, and needs you to type `yes`. The app never sees your password; the token goes to the macOS Keychain. To remove the stored token later: `.venv/bin/python -m mytrader.robinhood_login --forget` (then also disconnect the app inside Robinhood to revoke it).

## 6. Run

```bash
./run.sh              # real data
./run.sh --demo       # sample data, no keys, no network
```

Open <http://localhost:5173>. Ctrl-C stops both servers. If a port is busy, `run.sh` says so and exits.

How to tell which mode you are in: a **Demo data** badge in the header means demo mode. "Waiting for data" with the market closed is normal.

## 7. Tests

```bash
cd backend && .venv/bin/pytest            # backend
cd frontend && npx vitest run             # frontend
cd frontend && npx tsc --noEmit           # type check
```

## 8. What does not come with the repo

These are git-ignored on purpose. Recreate or copy them when you move machines:

| Item | Where | On a new machine |
| --- | --- | --- |
| API keys | `.env` | Recreate from `.env.example`. |
| Settings | `config.yaml` | Copy it, or start from `config.example.yaml`. |
| Robinhood token | macOS Keychain | Cannot be copied. Run the sign-in again (step 5). |
| Database: practice account, watchlist, saved news, trade log | `data/mytrader.db` | Copy the `data/` folder over to keep your history. Skip it to start fresh. |
| News you marked read | the browser's local storage | Per browser. It starts empty on a new one. |

## 9. Safety, in short

- The code can call exactly five Robinhood read tools and refuses everything else. The token itself is **not** read-only at Robinhood, so keep the Robinhood agentic account at $0, turn on trade approvals in the Robinhood app, and disconnect the app there if the machine is lost.
- Practice is a dummy account kept inside this app. Your Robinhood accounts are real and are only read.
- The server refuses to start unless it is bound to `127.0.0.1` or `localhost`.

## 10. Always-on (optional)

`scripts/launchd.sh install` runs the app in the background at login, with `status`, `restart` and `uninstall`.

macOS stops background jobs from reading `~/Documents`, `~/Desktop` and iCloud folders unless the programs doing the reading have **Full Disk Access**. Two ways out:

- **Keep the repo outside those folders** (for example `~/Developer/myTrader`). Nothing else is needed.
- **Or grant Full Disk Access** in System Settings, Privacy & Security, Full Disk Access (click +, then press Cmd+Shift+G to type a path). Add the Python the venv uses (`readlink -f backend/.venv/bin/python`) and Node (`readlink -f $(which node)`). The background job runs `scripts/serve.py` with that Python, so bash is not needed. Homebrew upgrades change those paths, so add them again after an upgrade. Then run `scripts/launchd.sh install`.

Check it worked with `scripts/launchd.sh status`: the log should show the servers starting, not "Operation not permitted".

## 11. Troubleshooting

- **"Port 8000 / 5173 is already in use"**: something is still running. Find it with `lsof -nP -iTCP:8000 -iTCP:5173 -sTCP:LISTEN` and stop it, then run again.
- **"Connection lost" banner**: the page reconnects by itself within seconds after a reload or restart. If it stays, check that the backend terminal is still running.
- **Demo data badge, or empty ideas**: you started with `--demo`, or `.env` is missing the Alpaca keys.
- **Robinhood says the sign-in expired**: run step 5 again.
- **First load shows "Building today's list"**: the morning list takes a minute or two the first time each day.
- **Ideas look stale before the open**: the list uses the last close plus overnight news. Live checks only run 9:30 to 4:00 Eastern.

## 12. Where things are

- `backend/mytrader/`: Python. `api/` (routes), `engine/` (morning list, signals, Autopilot, post-mortem), `portfolio/` (accounts, positions, practice book), `providers/` (Robinhood, Alpaca, Yahoo, demo).
- `frontend/src/`: React. `pages/` (Trade, Strategy, Learn, News), `components/`, `styles/app.css`.
- `docs/`: backtest results, spikes and design notes.
- `README.md`: what the app does, how Autopilot and the learning loop work, safeguards, known limits and what is next.
- `CLAUDE.md`: working agreements for Claude Code sessions.
