"""Value-free schema of a JSON-like value. Pure; no I/O.

Keeps field names that are part of the response schema, but never values. Dict keys that
look like data (contain a digit, ticker-like all caps, UUID-like, or contain spaces/@)
are collapsed to "<key>" so account numbers, symbols and names cannot leak through keys.
"""
from __future__ import annotations

import json
import re
from typing import Any

DYNAMIC_KEY = "<key>"
_UUID = re.compile(r"^[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}$")
_TICKER = re.compile(r"^[A-Z][A-Z.\-]{0,9}$")


def is_dynamic_key(key: object) -> bool:
    k = str(key)
    return bool(
        any(c.isdigit() for c in k)
        or _UUID.match(k)
        or _TICKER.match(k)
        or any(c in k for c in " @/\\")
    )


def _bucket(n: int) -> str:
    if n == 0:
        return "0"
    if n == 1:
        return "1"
    if n <= 10:
        return "2-10"
    if n <= 100:
        return "11-100"
    return ">100"


def merge(a: Any, b: Any) -> Any:
    if a == b:
        return a
    if isinstance(a, dict) and isinstance(b, dict) and "_oneOf" not in a and "_oneOf" not in b:
        out = dict(a)
        for k, v in b.items():
            out[k] = merge(out[k], v) if k in out else v
        return out
    opts: list[Any] = []
    for x in (a, b):
        for y in (x["_oneOf"] if isinstance(x, dict) and "_oneOf" in x else [x]):
            if y not in opts:
                opts.append(y)
    return {"_oneOf": sorted(opts, key=lambda o: json.dumps(o, sort_keys=True))}


def shape(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            key = DYNAMIC_KEY if is_dynamic_key(k) else str(k)
            s = shape(v)
            out[key] = merge(out[key], s) if key in out else s
        return out
    if isinstance(value, list):
        item: Any = None
        for v in value:
            s = shape(v)
            item = s if item is None else merge(item, s)
        return {"_list": _bucket(len(value)), "item": item}
    if isinstance(value, str):
        t = value.strip()
        if t[:1] in ("{", "["):
            try:
                return {"_json_text": shape(json.loads(t))}
            except ValueError:
                pass
        return "str"
    if value is None:
        return "null"
    return type(value).__name__
