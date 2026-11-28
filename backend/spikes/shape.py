"""Value-free schema of a JSON-like value. Pure; no I/O.

Dict keys are ALLOWLISTED: a key survives only if it is lowercase-first snake_case or
camelCase made solely of words in KNOWN_WORDS. Everything else (names, tickers, account
numbers, anything with digits, punctuation or capitals first) becomes "<key>". Over-collapsing
is fine; raw local files remain available to the human. Values are never kept.
"""
from __future__ import annotations

import json
import re
from typing import Any

DYNAMIC_KEY = "<key>"
KNOWN_WORDS = frozenset("""
account accounts acct number numbers no id ids type types kind name status state balance balances
buying power equity value values total cash portfolio position positions quantity qty price prices
cost average avg market day days change percent pct pnl realized unrealized profit loss gain gains
symbol symbols currency amount amounts date dates time times created updated at since from to until
start end period range content text structured is error errors result results data list holdings
holding shares share open close high low volume margin brokerage individual instrument instruments
side description message code owner email phone address meta annotations title tax lot lots basis
fee fees interest dividend dividends limits available withdrawable settled
unsettled mode level scope scopes url uri version count
page next previous cursor offset size currency usd long short
""".split())
_FIELD_RE = re.compile(r"^[a-z][a-zA-Z_]*$")


def is_dynamic_key(key: object) -> bool:
    k = str(key)
    if not _FIELD_RE.match(k):
        return True
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", k).lower().split("_")
    return not words or any(w not in KNOWN_WORDS for w in words)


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
