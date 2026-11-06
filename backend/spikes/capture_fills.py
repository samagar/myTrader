"""Capture the shape of Robinhood's trade history. Run from backend/: python -m spikes.capture_fills

Uses your existing sign-in, calls only get_accounts and get_pnl_trade_history, and writes the raw
reply to git-ignored data/spike/robinhood/. It prints field names only. Never paste the raw file."""
import asyncio
import json
import os
from pathlib import Path

from mytrader.config import REPO_ROOT, load_settings
from mytrader.providers.robinhood_auth import background_session
from spikes.field_names import collect  # value-free key paths
from spikes.robinhood_connect import ensure_ignored

TOOL = "get_pnl_trade_history"
OUT = REPO_ROOT / "data" / "spike" / "robinhood"


async def main() -> None:
    port = load_settings().robinhood.callback_port
    async with background_session(port) as session:
        listed = {t.name: t for t in (await session.list_tools()).tools}
        props = (listed[TOOL].input_schema or {}).get("properties", {})
        print("Inputs:", sorted(props))
        accounts = await session.call_tool("get_accounts", {})
        numbers = [a["account_number"] for a in accounts.structured_content["data"]["accounts"]]
        replies = []
        for number in numbers:
            res = await session.call_tool(TOOL, {"account_number": number})
            replies.append(res.model_dump(mode="json", exclude_none=True))
    path = OUT / f"{TOOL}.json"
    ensure_ignored(path)
    path.write_text(json.dumps(replies))
    os.chmod(path, 0o600)
    print(f"Saved {len(replies)} replies. Field names:")
    for key_path, kinds in sorted(collect(replies).items()):
        print(f"  {key_path}: {', '.join(sorted(kinds))}")


if __name__ == "__main__":
    asyncio.run(main())
