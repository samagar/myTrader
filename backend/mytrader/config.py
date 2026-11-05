from decimal import Decimal
from pathlib import Path

import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config.yaml"


class Goals(BaseModel):
    daily_pct: Decimal = Decimal("2")
    weekly_pct: Decimal = Decimal("10")
    monthly_pct: Decimal = Decimal("40")


class Risk(BaseModel):
    daily_loss_limit_pct: Decimal = Decimal("1")
    pdt_warn_equity: Decimal = Decimal("27500")


class Alerts(BaseModel):
    max_per_hour: int = 6
    cooldown_minutes: int = 30


class AI(BaseModel):
    monthly_budget_usd: Decimal = Decimal("20")
    warn_pct: int = 80
    pause_pct: int = 100


class Market(BaseModel):
    stale_after_seconds: int = 60


class Server(BaseModel):
    host: str = "127.0.0.1"  # local only; never bind elsewhere
    port: int = 8000


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    goals: Goals = Goals()
    risk: Risk = Risk()
    alerts: Alerts = Alerts()
    ai: AI = AI()
    market: Market = Market()
    server: Server = Server()
    database_url: str = "sqlite:///data/mytrader.db"

    # secrets, from .env / environment
    alpaca_api_key: str = ""
    alpaca_api_secret: str = ""
    ntfy_topic: str = ""


def load_settings(path: Path | None = None) -> Settings:
    """Defaults < config.yaml (path, or repo-root config.yaml if present); secrets from .env."""
    data: dict = {}
    cfg = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if cfg.is_file():
        data = yaml.safe_load(cfg.read_text()) or {}
    return Settings(**data)
