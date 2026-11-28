from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures


def test_the_harvest_result_is_kept_and_refresh_works_it_out_again(demo_client, monkeypatch):
    from mytrader.api import routes

    calls = []

    async def find(lots, sector_of):
        calls.append(len(lots))
        return {"candidates": [], "total_loss": "0", "skipped_shorts": 0, "caveats": []}

    monkeypatch.setattr(routes.harvest_mod, "find", find)
    first = demo_client.get("/api/harvest").json()
    again = demo_client.get("/api/harvest").json()
    assert first["cached"] is False and again["cached"] is True and again["as_of"] == first["as_of"] and len(calls) == 1
    refreshed = demo_client.get("/api/harvest?refresh=true").json()
    assert refreshed["cached"] is False and len(calls) == 2


def test_a_harvest_result_older_than_half_an_hour_is_worked_out_again(demo_client, monkeypatch):
    from datetime import timedelta

    from mytrader.api import routes

    calls = []

    async def find(lots, sector_of):
        calls.append(1)
        return {"candidates": [], "total_loss": "0", "skipped_shorts": 0, "caveats": []}

    monkeypatch.setattr(routes.harvest_mod, "find", find)
    demo_client.get("/api/harvest")
    container = demo_client.app.state.container
    container.harvest_cache["as_of"] -= timedelta(minutes=31)
    assert demo_client.get("/api/harvest").json()["cached"] is False and len(calls) == 2
