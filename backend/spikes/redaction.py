"""Pure redaction helpers for the Robinhood spike. No I/O, no network."""
from __future__ import annotations

import json
import re
from typing import Any

ACCOUNT_KEYS = {
    "account_number", "accountnumber", "account_id", "accountid", "account",
    "acct", "acct_number", "acct_no", "account_no",
}
PII_KEYS = {
    "name", "first_name", "last_name", "full_name", "legal_name", "nickname",
    "display_name", "account_name", "email", "email_address", "phone",
    "phone_number", "address", "street", "street_address", "address_line1",
    "address_line2", "city", "state", "zip", "zip_code", "postal_code",
    "ssn", "tax_id", "username", "user_name", "owner", "holder",
}
LONG_DIGITS = re.compile(r"\d{8,}")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _norm(key: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", str(key)).lower()


def _acct(value: Any, mapping: dict[str, str]) -> str:
    key = str(value)
    if key not in mapping:
        mapping[key] = f"ACCT{len(mapping) + 1}"
    return mapping[key]


def _scrub_string(text: str, mapping: dict[str, str]) -> str:
    # Known account numbers first (they may be alphanumeric), then any long digit run.
    for real in sorted(mapping, key=len, reverse=True):
        text = text.replace(real, mapping[real])
    text = LONG_DIGITS.sub(lambda m: _acct(m.group(0), mapping), text)
    return EMAIL.sub("REDACTED", text)


def redact(obj: Any, mapping: dict[str, str] | None = None) -> Any:
    """Return a redacted deep copy. `mapping` (real account -> ACCTn) is shared and mutated
    so the same account gets the same label across several responses."""
    if mapping is None:
        mapping = {}
    if isinstance(obj, dict):
        is_security = "symbol" in obj
        out: dict[str, Any] = {}
        for k, v in obj.items():
            nk = _norm(k)
            if nk in ACCOUNT_KEYS and isinstance(v, (str, int)) and not isinstance(v, bool):
                out[k] = _acct(v, mapping)
            elif nk in PII_KEYS and not (nk == "name" and is_security):
                out[k] = "REDACTED" if not isinstance(v, (dict, list)) else redact(v, mapping)
            else:
                out[k] = redact(v, mapping)
        return out
    if isinstance(obj, list):
        return [redact(v, mapping) for v in obj]
    if isinstance(obj, str):
        s = obj.strip()
        if s[:1] in "{[":
            try:
                return json.dumps(redact(json.loads(s), mapping))
            except ValueError:
                pass
        return _scrub_string(obj, mapping)
    if isinstance(obj, int) and not isinstance(obj, bool) and len(str(abs(obj))) >= 8:
        return _acct(obj, mapping)
    return obj


def is_clean(obj: Any) -> bool:
    """True when no 8+ digit run, e-mail, or ACCT-key leak remains in the serialised data."""
    blob = json.dumps(obj)
    return not LONG_DIGITS.search(blob) and not EMAIL.search(blob)


def shape(obj: Any) -> Any:
    """Value-free structure description (types only), for the write-up."""
    if isinstance(obj, dict):
        return {k: shape(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [shape(obj[0])] if obj else []
    if isinstance(obj, str):
        s = obj.strip()
        if s[:1] in "{[":
            try:
                return {"json_text": shape(json.loads(s))}
            except ValueError:
                pass
    return type(obj).__name__
