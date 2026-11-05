# Phase 1 connection spike

Date prepared: 2026-11-05. Status: scripts written, not yet run by the user.
Everything below marked "Pending the user's run" needs the user's own Robinhood login or Alpaca keys.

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

Pending the user's run.

## 3. Token lifetime

Pending the user's run. The script prints `expires_in` and whether a refresh token was issued.

## 4. Response shapes

Pending the user's run. Redacted fixtures land in `backend/tests/fixtures/robinhood/`; value-free shapes and timings land in `_run_summary.json` beside them.

## 5. Rate limits and timing

Pending the user's run. The script records per-call seconds only; rate limits will need deliberate repeat calls if timing looks tight.

## 6. Alpaca SIP history (free plan)

Pending the user's run. Reference from https://alpaca.markets/data on 2026-11-05: Free is IEX only, 200 API calls/min, "15 minute delay via API"; Algo Trader Plus is $99/mo with all US exchanges. The page did not state a SIP delay rule for historical bars, hence the check at 20 and 5 minutes ago.

## How to run

```
cd backend
.venv/bin/python -m spikes.robinhood_connect     # opens your browser; Keychain stores tokens
.venv/bin/python -m spikes.alpaca_history        # needs ALPACA_API_KEY/SECRET in repo-root .env
grep -rE '[0-9]{8,}' tests/fixtures/robinhood    # expect no output
.venv/bin/python -m spikes.robinhood_connect --forget   # optional: remove stored tokens
```
