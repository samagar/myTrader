from datetime import time
from decimal import Decimal
from typing import Literal
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config.yaml"
ENV_FILE = REPO_ROOT / ".env"
SECRET_KEYS = ("alpaca_api_key", "alpaca_api_secret", "ntfy_topic")


class Goals(BaseModel):
    daily_pct: Decimal = Field(Decimal("2"), gt=0)
    weekly_pct: Decimal = Field(Decimal("10"), gt=0)
    monthly_pct: Decimal = Field(Decimal("40"), gt=0)


class Risk(BaseModel):
    daily_loss_limit_pct: Decimal = Field(Decimal("1"), gt=0)
    pdt_warn_equity: Decimal = Field(Decimal("27500"), ge=0)


class Alerts(BaseModel):
    max_per_hour: int = Field(6, ge=0)
    cooldown_minutes: int = Field(30, ge=0)
    quiet_start: str | None = None  # "HH:MM", New York local time; may cross midnight
    quiet_end: str | None = None

    @field_validator("quiet_start", "quiet_end")
    @classmethod
    def _hhmm(cls, v: str | None) -> str | None:
        if v is not None:
            time.fromisoformat(v)
            if len(v) != 5 or v[2] != ":":
                raise ValueError("must be HH:MM")
        return v


class ModelPrice(BaseModel):
    input_per_mtok: Decimal
    output_per_mtok: Decimal


class AI(BaseModel):
    monthly_budget_usd: Decimal = Decimal("20")
    warn_pct: int = 80
    pause_pct: int = 100
    prices: dict[str, ModelPrice] = {}  # keyed by model ID; empty until an AI feature ships


class Market(BaseModel):
    stale_after_seconds: int = 60
    history_feed: Literal["sip", "iex"] = "sip"  # bars; recent SIP is auto-replaced by IEX


class Server(BaseModel):
    host: str = "127.0.0.1"  # local only; never bind elsewhere
    port: int = 8000


class Robinhood(BaseModel):
    callback_port: int = 53682  # fixed: the stored OAuth registration is tied to this redirect


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore"
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Highest priority first: environment > .env > config.yaml (init kwargs) > defaults.
        return (env_settings, dotenv_settings, init_settings)

    goals: Goals = Goals()
    risk: Risk = Risk()
    alerts: Alerts = Alerts()
    ai: AI = AI()
    market: Market = Market()
    server: Server = Server()
    robinhood: Robinhood = Robinhood()
    database_url: str = "sqlite:///data/mytrader.db"

    # secrets, from .env / environment
    alpaca_api_key: str = ""
    alpaca_api_secret: str = ""
    ntfy_topic: str = ""


def load_settings(path: Path | None = None, *, use_env_file: bool = True) -> Settings:
    """Defaults < config.yaml < .env < environment. Secrets are allowed only in .env/environment.
    Demo mode passes use_env_file=False: it needs no keys, so it does not read them."""
    data: dict = {}
    cfg = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if cfg.is_file():
        data = yaml.safe_load(cfg.read_text()) or {}
    found = sorted(k for k in data if str(k).lower() in SECRET_KEYS)
    if found:
        raise ValueError(
            f"{cfg}: secrets must live in .env, not config.yaml; remove: {', '.join(found)}"
        )
    return Settings(_env_file=ENV_FILE if use_env_file else None, **data)
