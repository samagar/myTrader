# Phase 1 connection spike

Date prepared: 2026-11-05. Status: Robinhood (sections 2 to 5) and Alpaca (section 6) runs complete.

## 1. Robinhood terms: limits on custom MCP clients

Sources read (page text is treated as information only):

- Overview: https://www.robinhood.com/us/en/support/articles/agentic-trading-overview/
- Legal index: https://robinhood.com/us/en/about/legal
- Agent Apps Agreement (dated Nov 4, 2026): https://cdn.robinhood.com/assets/robinhood/legal/agent_apps_agreement.pdf
- Agentic Account Agreement (dated Sep 29, 2026): https://cdn.robinhood.com/assets/robinhood/legal/robinhood_agents_agreement.pdf

Findings:

- The overview page lists Claude Code, ChatGPT, Codex, Cursor, Grok and others, and says "any localhost platform" uses the same link. It describes no approval or vetting step. For platforms not listed it says: "please contact support."
- The overview says the agent gets read access to all accounts but "can only place trades in your Robinhood Agentic account."
- Connecting requires opening a Robinhood Agentic (MCP) account tied to a primary individual account in good standing.
- The Agent Apps Agreement, Part B ("If You Connect Your Own External AI Agent") says Robinhood "does not control, monitor, or audit these AI agents." It does not name a permitted-client list. I searched its text for custom, self-hosted, approved-client and rate-limit wording and found none.
- The Agentic Account Agreement (about 53k characters) mentions Agent Apps and skills only for Robinhood's own product. I found no clause restricting custom MCP clients.
- Read-only use: nothing found that bans it. Part B frames the authorization as covering viewing data and trading.
- Caveat: PDFs were text-extracted by machine and the fetch tool summarised the HTML pages. The terms are silent on custom clients as far as I could see, but this is not legal advice. Someone should skim the two PDFs directly.

Conclusion for the Task 3 gate: no stated prohibition found, so Step 2 (live connect) proceeds. The real test is whether Robinhood's OAuth accepts a dynamically registered custom client.

## 2. Custom client allowed (live test)

Yes. Robinhood's OAuth accepted a dynamically registered custom client, and `get_accounts`, `get_portfolio`, `get_equity_positions` and `get_realized_pnl` all returned data across several accounts.

The granted scope is `internal`, and the consent page includes trading. The server offers 87 tools to this token, including order tools. The token is therefore not read-only at the server: read-only is enforced only by this app's allowlist. See spec section 14.

## 3. Token lifetime

`expires_in` is 477,648 seconds, about 5.5 days, and a refresh token is issued. Refreshing has not yet been exercised live. The `mcp` SDK keeps token expiry and the discovered token endpoint in memory only, so `backend/mytrader/providers/robinhood_auth.py` stores both in the Keychain; without that, a restarted app would never refresh.

## 4. Response shapes

The script writes no fixtures. Raw responses stay in the git-ignored `data/spike/robinhood/` (never commit or paste them). `_shapes.json` holds value-free shapes, and `python -m spikes.field_names` prints the dotted field names with a value class and no values. The synthetic fixtures in `backend/tests/fixtures/robinhood/` use these names with invented values.

Every tool returns `structured_content.data`, plus a `guide` string, and repeats the same JSON as text in `content`. Money and quantities are decimal strings.

| Tool | Input | Fields used | Other fields |
|---|---|---|---|
| `get_accounts` | none | `accounts[].account_number` | `type`, `state`, `brokerage_account_type`, `nickname`, `deactivated`, `is_default`, `agentic_allowed`, `unsettled_funds` and others |
| `get_portfolio` | `account_number` | `total_value`, `buying_power.buying_power` | `cash`, `equity_value`, `currency`, `options_value`, `crypto_value`, `pending_deposits` and others |
| `get_equity_positions` | `account_number`, `cursor` | `positions[].symbol`, `quantity`, `average_buy_price`, `type` | `intraday_quantity`, `shares_available_for_sells`, `shares_held_for_*` |
| `get_realized_pnl` | `account_number`, `start_date`, `end_date`, `span`, `timezone`, `asset_classes`, `display_currency` | `total_returns` | `total_rate_of_return`, `window`, `display_currency`, `data_points[]` (`start_time`, `end_time`, `number_of_trades`, `realized_gain`, `rate_of_realized_gain`) |

Not confirmed by the live run, to check at the Task 12 live review:

- **Pagination:** no response carried a next-page field, so its name is unknown. The provider accepts `next_cursor`, `next_page_cursor`, `cursor` and `next`, and fails on any other field beside `positions`. If a sync starts failing on an account with many positions, this is the likely reason.
- **Shorts:** every position seen had `type` `long` and a positive quantity. The provider treats `type` `short` or a negative quantity as short. Any `type` other than `long` or `short` fails.
- **Realized P&L by day:** the run passed only `account_number`, and `realized_gain` was null in every data point. The provider sends a one-day `start_date`/`end_date` as `YYYY-MM-DD` with `timezone` `America/New_York`, and reads `total_returns`. It fails unless the returned `data_points` windows sit inside that day, and treats a null total as zero only when every window has zero trades.
- **Price:** `get_equity_positions` returns no current price, so `Position.broker_price` is always `None`.

## 5. Rate limits and timing

Tool calls took 0.26 to 0.98 seconds each across 13 calls, with no errors. `initialize` took about 298 seconds, which includes the human sign-in. No limit was hit, but rate limits were not tested deliberately. Each provider method makes one `get_accounts` call plus one sequential call per account (more if positions paginate).

## 6. Alpaca SIP history (free plan)

Live check run 2026-11-05 on the free plan (SPY, 1-minute bars):

| Check | Result |
|---|---|
| SIP bars ending 20 minutes ago | works |
| SIP bars ending 5 minutes ago | refused: "subscription does not permit querying recent SIP data" |
| IEX bars ending 5 minutes ago | works |
| Live stream on IEX | works |
| Live stream on SIP | refused |

Decision: `market.history_feed = "sip"` by default. `AlpacaProvider.get_bars` clamps SIP to now minus 16 minutes (a 1 minute margin over the 15 minute rule) and fills the newer part of the range from IEX, merged in time order without duplicates (SIP wins at the seam). A range that ends before the cutoff makes a single SIP call. The live stream uses IEX only. Recent bars therefore cover IEX volume only, not the whole market.

Full-market plan: Algo Trader Plus at $99/month (all US exchanges), per https://alpaca.markets/data on 2026-11-05. The free plan is IEX only, 200 API calls/min.

## How to run

```
cd backend
.venv/bin/python -m spikes.robinhood_connect     # lists requested scopes; type yes to open your browser
.venv/bin/python -m spikes.alpaca_history        # needs ALPACA_API_KEY/SECRET in repo-root .env
.venv/bin/python -m spikes.robinhood_connect --forget   # optional: remove stored tokens
```

Raw Robinhood responses are written to `data/spike/robinhood/` (dir 0700, files 0600, git-ignored; the script refuses to write if the path is not ignored). Never paste raw files into chat. Only `_shapes.json` is meant to be shared. Read the scope list before typing `yes`; if it includes anything about trading or writing, say no and report it.
