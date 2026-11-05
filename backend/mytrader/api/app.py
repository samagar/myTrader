from fastapi import FastAPI

from mytrader.config import Settings


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="myTrader")
    app.state.settings = settings

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
