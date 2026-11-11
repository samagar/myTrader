"""One JSON shape for every REST reply and WebSocket message.

Decimals become plain strings, so money never passes through a float. None stays null: unknown
is never sent as 0. Dates and timestamps are ISO 8601. Account numbers show their last four
characters only: the service keeps them whole, and nothing that leaves the app needs more.
"""
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any


def mask_account(account: str) -> str:
    return f"\u2022\u2022\u2022\u2022{account[-4:]}"


def _field(name: str, value: Any) -> Any:
    if name == "accounts":
        return [mask_account(a) for a in value]
    if name == "account" and isinstance(value, str):
        return mask_account(value)
    return to_json(value)


def to_json(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if is_dataclass(value):
        return {f.name: _field(f.name, getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, dict):
        return {str(k): to_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json(v) for v in value]
    raise TypeError(f"cannot send {type(value).__name__} as JSON")
