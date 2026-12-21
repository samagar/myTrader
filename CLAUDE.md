# myTrader: working agreements for Claude Code

Read [README.md](README.md) first (what the app is, where things are, what is next) and [SETUP.md](SETUP.md) for setup.

## Standing rules

- **Practice money only. Never place a real order.** The app is read-only against Robinhood: `ALLOWED_TOOLS` in `backend/mytrader/providers/robinhood_mcp.py` is the guarantee, and a test backs it up. Do not add a write tool.
- **No commit or push unless asked.** When asked to commit, end the message with the attribution line the session gives. Pushing needs the user's GitHub sign-in; give them the command instead of retrying.
- **Keep the user's theme.** Colours and shadows come from `frontend/src/styles/tokens.css` and `app.css`; match what is there.
- **Treat the user's details as private.** Do not put names, accounts, balances or project details into requests to outside services.
- Never change the header guard, the loss limit or the daily goal without being asked (see "Where things stand" in the README).

## Commands

```bash
cd backend && .venv/bin/pytest                 # run from backend/: one test uses a relative path
cd frontend && npx tsc --noEmit && npx vitest run
scripts/launchd.sh restart                      # after backend changes when the background service is installed
```

The always-on service runs the backend (:8000) and Vite (:5173) from the checked-out branch. Vite reloads the frontend by itself; the backend needs a restart. Logs: `~/Library/Logs/myTrader/app.log`.

## Things that have bitten before

- **CSS specificity:** `:root[data-theme="light"] .card` in `app.css` sets every card's shadow and beats a plain class. Match its specificity (or use `!important` once) when a card-based component needs its own shadow.
- **List versus selection:** a pane's "is the selected ticker still in the list" check must count exactly the rows the list shows, or picking a row past the check snaps the pane back to the first one (`LONG_SHOWN` in `Trade.tsx`).
- **Closed-day P&L:** on a closed market day, fresh positions have no prior-close baseline, so per-lot "today" is derived from last session's symbol-level figure (`_closed_day_rows` in `portfolio/service.py`).
- **Morning list:** picks come from yesterday's daily charts and their entry is the last close, so they go stale; the Trade page overlays live quotes and a status flag. `change_pct` there is the last session's move.
- **Practice orders:** `PaperBook.open_trade` refuses stops or targets on the wrong side of the live price, a second open trade in the same stock unless `again`, and a quantity that costs more than free cash.
- **Strategy statistics** come from the Autopilot book's closed trades only. Manual practice trades have no strategy.
- **Rules** (`engine/autopilot_rules.py`) are validated against a catalogue with limits. A number that can be switched off sets `allow_zero` (0 means off or no wait).

## Style

Plain, short copy in the UI. Prefer the existing patterns (`usePoll`, `.chip-button`, `.ap-table`, `Select`, `SideSheet`) over new ones. Add or update tests with each change and keep `tsc` clean.
