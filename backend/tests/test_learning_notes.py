from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures


def test_notes_can_be_added_listed_and_deleted(demo_client):
    r = demo_client.post("/api/learn/notes", json={"text": "  Never chase the first candle  ", "symbol": "aapl"})
    assert r.status_code == 200
    note = r.json()
    assert note["text"] == "Never chase the first candle" and note["symbol"] == "AAPL" and note["source"] == "manual"
    listed = demo_client.get("/api/learn/notes").json()
    assert [n["id"] for n in listed] == [note["id"]]
    assert listed[0]["created_at"].endswith(("Z", "+00:00")), "the time must say it is UTC"
    assert demo_client.delete(f"/api/learn/notes/{note['id']}").status_code == 200
    assert demo_client.get("/api/learn/notes").json() == []
    assert demo_client.delete(f"/api/learn/notes/{note['id']}").status_code == 404


def test_an_empty_note_is_refused(demo_client):
    assert demo_client.post("/api/learn/notes", json={"text": "   "}).status_code == 422


def test_chat_without_a_key_says_so_and_needs_no_symbol(demo_client):
    r = demo_client.post("/api/chat", json={"messages": [{"role": "user", "content": "How am I doing?"}]})
    assert r.status_code == 409


def test_chat_context_shares_positions_only_as_symbol_direction_and_percent(demo_client):
    import asyncio
    import json

    from mytrader.api import routes

    ctx = asyncio.run(routes._chat_context(demo_client.app.state.container))
    positions = ctx.get("real_positions", [])
    assert positions, "the demo account holds positions"
    for p in positions:
        assert set(p) == {"symbol", "direction", "day_move_pct", "total_return_pct"}
    blob = json.dumps(ctx, default=str)
    assert "••••" not in blob and "buying_power" not in blob and "qty" not in blob


def test_chat_route_sends_real_positions_to_sonnet_without_a_serialisation_error(demo_client, monkeypatch):
    """The facts include percentages for held positions; they must go through to_json."""
    from mytrader.ai.chat import ChatResult

    container = demo_client.app.state.container
    seen = {}

    async def reply(facts, history, **kw):
        seen["facts"] = facts
        return ChatResult("You hold a few names.", [])

    monkeypatch.setattr(container.chat, "reply", reply)
    monkeypatch.setattr(container.chat, "available", lambda: None)
    r = demo_client.post("/api/chat", json={"messages": [{"role": "user", "content": "How am I doing?"}]})
    assert r.status_code == 200 and r.json()["reply"] == "You hold a few names."
    assert seen["facts"]["real_positions"]
