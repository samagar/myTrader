import os
import tempfile
from datetime import time
from decimal import Decimal
from typing import Any, Literal
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config.yaml"
ENV_FILE = REPO_ROOT / ".env"
LOCAL_HOSTS = ("127.0.0.1", "localhost")  # the only hosts the server binds to or accepts
SECRET_KEYS = ("alpaca_api_key", "alpaca_api_secret", "ntfy_topic", "anthropic_api_key")
EDITABLE_SECTIONS = ("goals", "risk", "signals", "alerts", "ai")  # the rest needs a restart, or is unsafe
PUBLIC_SECTIONS = (*EDITABLE_SECTIONS, "market", "server", "robinhood")


class Goals(BaseModel):
    daily_pct: Decimal = Field(Decimal("2"), gt=0)
    weekly_pct: Decimal = Field(Decimal("10"), gt=0)
    monthly_pct: Decimal = Field(Decimal("40"), gt=0)
    daily_usd: Decimal | None = Field(None, gt=0)  # the daily goal in dollars, on your Day accounts; replaces daily_pct when set


class Risk(BaseModel):
    daily_loss_limit_pct: Decimal = Field(Decimal("1"), gt=0)
    daily_loss_limit_usd: Decimal | None = Field(None, gt=0)  # the daily loss limit in dollars, on your Day accounts
    pdt_warn_equity: Decimal = Field(Decimal("27500"), ge=0)


class Signals(BaseModel):
    risk_per_trade_pct: Decimal = Field(Decimal("0.5"), gt=0)
    max_trades_per_day: int = Field(5, ge=1)
    alert_score: int = Field(80, ge=0, le=100)
    a_plus_score: int = Field(90, ge=0, le=100)
    max_spread_pct: Decimal = Field(Decimal("0.3"), gt=0)
    allow_swing_into_earnings: bool = False
    paper_mode: bool = True
    opinion_score: int = Field(80, ge=0, le=100)
    opinion_daily_cap: int = Field(20, ge=0)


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
    monthly_budget_usd: Decimal = Field(Decimal("20"), ge=0)
    warn_pct: int = 80
    pause_pct: int = 100
    prices: dict[str, ModelPrice] = {  # per million tokens, keyed by model ID
        "claude-sonnet-5-5": ModelPrice(input_per_mtok=Decimal("2"), output_per_mtok=Decimal("10")),
    }

    @model_validator(mode="after")
    def _warn_before_pause(self) -> "AI":
        if not 0 < self.warn_pct < self.pause_pct <= 100:
            raise ValueError("need 0 < warn_pct < pause_pct <= 100")
        return self


class Market(BaseModel):
    stale_after_seconds: int = 60
    history_feed: Literal["sip", "iex"] = "sip"  # bars; recent SIP is auto-replaced by IEX
    ignored_symbols: list[str] = []  # holdings with no market price, left out of the portfolio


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
    signals: Signals = Signals()
    alerts: Alerts = Alerts()
    ai: AI = AI()
    market: Market = Market()
    server: Server = Server()
    robinhood: Robinhood = Robinhood()
    database_url: str = "sqlite:///data/mytrader.db"

    # secrets, from .env / environment
    alpaca_api_key: str = ""
    anthropic_api_key: str = ""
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


class SettingsRejected(ValueError):
    """A settings change failed. `problems` names fields only and never repeats the input."""

    def __init__(self, problems: list[dict[str, Any]]) -> None:
        super().__init__("settings rejected")
        self.problems = problems


def public_settings(settings: Settings) -> dict[str, Any]:
    """Settings the UI may see: no secrets, no database location."""
    return {name: getattr(settings, name).model_dump() for name in PUBLIC_SECTIONS}


def _problem(where: list[Any], message: str) -> dict[str, Any]:
    return {"loc": where, "msg": message}


def validate_patch(settings: Settings, patch: Any) -> dict[str, BaseModel]:
    """Each changed section as it would be after the patch, checked by its Settings model.
    Nothing is applied unless every part passes."""
    if not isinstance(patch, dict):
        raise SettingsRejected([_problem([], "Send an object of settings sections.")])
    problems: list[dict[str, Any]] = []
    sections: dict[str, BaseModel] = {}
    for name, changes in patch.items():
        if name.lower() in SECRET_KEYS:
            problems.append(_problem([name], "Secrets belong in .env."))
        elif name not in EDITABLE_SECTIONS:
            problems.append(_problem([name], "This setting cannot be changed here."))
        elif not isinstance(changes, dict):
            problems.append(_problem([name], "Send an object of fields."))
        else:
            current = getattr(settings, name)
            unknown = [key for key in changes if key not in type(current).model_fields]
            problems += [_problem([name, key], "Unknown setting.") for key in unknown]
            try:
                sections[name] = type(current).model_validate({**current.model_dump(), **changes})
            except ValidationError as exc:
                errors = exc.errors(include_input=False, include_url=False, include_context=False)
                problems += [_problem([name, *e["loc"]], e["msg"]) for e in errors]
    if problems:
        raise SettingsRejected(problems)
    return sections


def save_patch(path: Path, sections: dict[str, BaseModel], patch: dict[str, dict]) -> None:
    """Write the changed fields into config.yaml, all at once or not at all."""
    data = (yaml.safe_load(path.read_text()) or {}) if path.is_file() else {}
    for name, changes in patch.items():
        dumped = sections[name].model_dump(mode="json")
        data[name] = {**(data.get(name) or {}), **{key: dumped[key] for key in changes}}
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".config-", suffix=".yaml")
    try:
        with os.fdopen(handle, "w") as file:
            yaml.safe_dump(data, file, sort_keys=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def apply_patch(settings: Settings, sections: dict[str, BaseModel]) -> None:
    """Update the live sections in place: the dispatcher and ledger hold references to them."""
    for name, section in sections.items():
        current = getattr(settings, name)
        for field in type(section).model_fields:
            setattr(current, field, getattr(section, field))
