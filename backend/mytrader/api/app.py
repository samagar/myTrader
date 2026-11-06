from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from mytrader.api.ws import origin_allowed
from mytrader.config import Settings

if TYPE_CHECKING:
    from mytrader.container import Container

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
LOCAL_HOSTS = ["127.0.0.1", "localhost"]


def create_app(settings: Settings, container: "Container | None" = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if container is not None:
            await container.start()
        try:
            yield
        finally:
            if container is not None:
                await container.stop()

    app = FastAPI(title="myTrader", lifespan=lifespan)
    app.state.settings = settings
    app.state.container = container

    @app.middleware("http")
    async def refuse_other_sites(request: Request, call_next):
        """A web page can post to a localhost port, so writes must come from this app."""
        if request.method not in SAFE_METHODS and not origin_allowed(request.headers.get("origin")):
            return JSONResponse({"detail": "Requests from other sites are refused."}, status_code=403)
        return await call_next(request)

    # DNS rebinding points a website's own name at 127.0.0.1, which makes its reads same-origin
    # with no Origin header to check. The Host header still carries that name. Added last, so
    # it runs first, and it covers /ws, /docs and /openapi.json too.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS, www_redirect=False)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if container is not None:
        from mytrader.api.routes import router
        from mytrader.api.ws import router as ws_router

        app.include_router(router)
        app.include_router(ws_router)
    return app
