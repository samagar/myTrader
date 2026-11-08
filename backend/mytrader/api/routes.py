"""REST API. Replies go through to_json, so money is a string and unknown is null."""
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select

from mytrader.api.serialize import to_json
from mytrader.config import SettingsRejected, public_settings
from mytrader.container import Container
from mytrader.db import session_scope
from mytrader.engine.signals import Signal
from mytrader.portfolio.calendar import NY
from mytrader.portfolio.tables import DailyBaseline

router = APIRouter(prefix="/api")


def _container(request: Request) -> Container:
    return request.app.state.container


@router.get("/portfolio")
async def portfolio(request: Request) -> Any:
    return to_json(_container(request).portfolio.view())


@router.get("/goals")
async def goals(request: Request) -> Any:
    return to_json(_container(request).goals_view())


@router.get("/regime")
async def regime(request: Request) -> Any:
    return to_json(_container(request).regime.last)


@router.get("/status")
async def status(request: Request) -> Any:
    return to_json(_container(request).status_view())


@router.get("/ai/usage")
async def ai_usage(request: Request) -> Any:
    ledger = _container(request).ledger
    return {**to_json(ledger.totals()), "can_spend": ledger.can_spend()}


def _months_back(today: date, months: int) -> date:
    index = today.year * 12 + today.month - 1 - months
    year, month = divmod(index, 12)
    month += 1
    last = (date(year + (month == 12), month % 12 + 1, 1) - date(year, month, 1)).days
    return date(year, month, min(today.day, last))


@router.get("/equity-history")
async def equity_history(
    request: Request, range: Literal["1m", "3m", "ytd"] = Query("1m")
) -> Any:
    """Start-of-day account value per trading day. It includes deposits and withdrawals, so it
    is the account's value, not a measure of performance."""
    container = _container(request)
    today = container.clock().astimezone(NY).date()
    since = {"1m": _months_back(today, 1), "3m": _months_back(today, 3), "ytd": date(today.year, 1, 1)}[range]
    with session_scope(container.engine) as session:
        rows = session.execute(
            select(DailyBaseline.day, DailyBaseline.equity)
            .where(DailyBaseline.day >= since)
            .order_by(DailyBaseline.day)
        ).all()
    return [{"day": day.isoformat(), "equity": str(equity)} for day, equity in rows]


class Action(BaseModel):
    action: Literal["taken", "skipped"]


def _signal(container: Container, signal_id: int) -> Signal:
    signal = container.signals.get(signal_id)
    if signal is None:
        raise HTTPException(404, detail="No such signal.")
    return signal


@router.get("/signals")
async def signals(request: Request, state: Literal["open", "today"] = Query("today")) -> Any:
    store = _container(request).signals
    return to_json(store.open() if state == "open" else store.today())


@router.get("/signals/{signal_id}/bars")
async def signal_bars(request: Request, signal_id: int) -> Any:
    container = _container(request)
    return to_json(await container.signal_bars(_signal(container, signal_id)))


@router.post("/signals/{signal_id}/action")
async def signal_action(request: Request, signal_id: int, body: Action) -> Any:
    container = _container(request)
    _signal(container, signal_id)
    updated = container.signals.set_action(signal_id, body.action)
    if updated is None:
        raise HTTPException(409, detail="This signal has ended.")
    await container.publish("signals", "guard")
    return to_json(updated)


@router.post("/signals/{signal_id}/opinion")
async def signal_opinion(request: Request, signal_id: int) -> Any:
    container = _container(request)
    opinion = await container.opinion.review(_signal(container, signal_id), {}, auto=False)
    await container.publish("signals")
    return {"opinion": to_json(opinion)}


@router.get("/guard")
async def guard(request: Request) -> Any:
    return to_json(_container(request).guard_view())


@router.get("/in-play")
async def in_play(request: Request) -> Any:
    return to_json(_container(request).in_play_view())


@router.get("/record")
async def record(request: Request) -> Any:
    return to_json(_container(request).record_view())


@router.get("/settings")
async def read_settings(request: Request) -> Any:
    return to_json(public_settings(_container(request).settings))


@router.patch("/settings")
async def patch_settings(request: Request) -> Any:
    container = _container(request)
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(422, detail="The body must be JSON.") from None
    try:
        container.update_settings(body)
    except SettingsRejected as exc:
        raise HTTPException(422, detail=exc.problems) from None
    await container.publish("goals")
    return to_json(public_settings(container.settings))


@router.post("/robinhood/reconnect")
async def reconnect(request: Request) -> Any:
    container = _container(request)
    command = container.reconnect()
    container.sync_soon()
    await container.publish("status")
    return {"command": command}


class WatchBody(BaseModel):
    symbol: str


@router.get("/watchlist")
async def watchlist(request: Request) -> Any:
    return _container(request).watchlist.symbols()


@router.post("/watchlist")
async def watch_add(request: Request, body: WatchBody) -> Any:
    container = _container(request)
    try:
        container.watchlist.add(body.symbol)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from None
    if container.morning:
        container.morning.invalidate()
    return container.watchlist.symbols()


@router.delete("/watchlist/{symbol}")
async def watch_remove(request: Request, symbol: str) -> Any:
    container = _container(request)
    container.watchlist.remove(symbol)
    if container.morning:
        container.morning.invalidate()
    return container.watchlist.symbols()


@router.get("/morning")
async def morning(request: Request) -> Any:
    service = _container(request).morning
    if service is None:
        return {"as_of": None, "picks": [], "watchlist": [], "building": False}
    return to_json(service.view())


@router.get("/technicals/{symbol}")
async def technicals(request: Request, symbol: str) -> Any:
    service = _container(request).morning
    result = await service.technicals(symbol.upper()) if service else None
    if result is None:
        raise HTTPException(404, detail="Not enough price history for that symbol.")
    return to_json(result)


@router.get("/news")
async def news(request: Request) -> Any:
    service = _container(request).morning
    rows = await service.headlines() if service else []
    return to_json([
        {"id": h.id, "symbols": h.symbols, "title": h.title, "source": h.source, "url": h.url,
         "ts": h.ts, "catalyst": h.catalyst, "lean": h.lean}
        for h in rows
    ])
