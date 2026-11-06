"""WebSocket /ws: the full state on connect, then updates as they happen."""
import asyncio
import logging
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

log = logging.getLogger(__name__)
router = APIRouter()

LOCAL_HOSTS = ("localhost", "127.0.0.1")
SEND_TIMEOUT = 5.0
POLICY_VIOLATION = 1008
TRY_AGAIN_LATER = 1013


def origin_allowed(origin: str | None) -> bool:
    """Any website can reach a localhost port from the user's browser, but browsers always say
    which site is asking. No Origin header means no browser: curl, or a test client."""
    if origin is None:
        return True
    try:
        parts = urlsplit(origin)
        return parts.scheme in ("http", "https") and parts.hostname in LOCAL_HOSTS
    except ValueError:
        return False


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def broadcast(self, message: dict) -> None:
        for client in list(self.clients):
            try:
                await asyncio.wait_for(client.send_json(message), SEND_TIMEOUT)
            except Exception as exc:  # noqa: BLE001 - one dead socket must not stop the rest
                log.info("dropping a WebSocket client: %s", type(exc).__name__)
                await self._drop(client)

    async def _drop(self, client: WebSocket) -> None:
        """Close it as well, or the dashboard sits on an open socket that gets no updates and
        never runs its reconnect."""
        self.clients.discard(client)
        try:
            await asyncio.wait_for(client.close(code=TRY_AGAIN_LATER), SEND_TIMEOUT)
        except Exception as exc:  # noqa: BLE001 - it may be gone already
            log.info("could not close a WebSocket client: %s", type(exc).__name__)


@router.websocket("/ws")
async def live(websocket: WebSocket) -> None:
    if not origin_allowed(websocket.headers.get("origin")):
        await websocket.close(code=POLICY_VIOLATION)
        return
    container = websocket.app.state.container
    await websocket.accept()
    try:
        for message in container.state_messages():
            await websocket.send_json(message)
        container.hub.clients.add(websocket)  # after the state, so messages stay in order
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        container.hub.clients.discard(websocket)
