"""Print the real field names of the spike's raw Robinhood responses, with no values.

Run from backend/:   .venv/bin/python -m spikes.field_names
Output is per tool: a dotted key path and a value class. Only keys matching KEY_RE print;
any other key (ticker, account number, name) prints as "<key>". Values never print.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "spike" / "robinhood"
KEY_RE = re.compile(r"^[a-z][a-z0-9_]*\Z")
DECIMAL_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)\Z")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}.*)?\Z")


def key_label(key: object) -> str:
    return key if isinstance(key, str) and KEY_RE.match(key) else "<key>"


def value_class(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if DECIMAL_RE.match(value):
        return "decimal-string"
    return "iso-datetime" if ISO_RE.match(value) else "str"


def collect(value: Any, path: str = "", out: dict[str, set[str]] | None = None) -> dict[str, set[str]]:
    out = {} if out is None else out
    if isinstance(value, dict):
        if not value:
            out.setdefault(path, set()).add("empty")
        for k, v in value.items():
            collect(v, f"{path}.{key_label(k)}" if path else key_label(k), out)
    elif isinstance(value, list):
        if not value:
            out.setdefault(path, set()).add("empty")
        for v in value:
            collect(v, f"{path}[]", out)
    else:
        out.setdefault(path, set()).add(value_class(value))
    return out


def main(raw_dir: Path = RAW_DIR) -> int:
    for file in sorted(raw_dir.glob("get_*.json")):
        print(f"== {file.stem}")
        for path, classes in sorted(collect(json.loads(file.read_text())).items()):
            print(f"{path}: {'|'.join(sorted(classes))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
