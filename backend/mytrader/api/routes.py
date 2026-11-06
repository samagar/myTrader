"""REST API. Replies go through to_json, so money is a string and unknown is null."""
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from mytrader.api.serialize import to_json
from mytrader.config import SettingsRejected, public_settings
from mytrader.container import Container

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
    await container.publish("status")
    return {"command": command}
