"""On-disk bar cache: data/bars/<timeframe>/<symbol>.parquet.

Only completed data is cached. Bars from the current unfinished session, and anything within 16
minutes of now (the free plan's SIP delay, so a bar may still be revised), are fetched fresh each
time and never written, so a partial bar can't stick. Prices are stored as strings so Decimal
stays exact. A symbol with no bars gets no file: absence is the record, and it is not an error.
"""
from __future__ import annotations

import asyncio

import logging
import os
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

from mytrader.config import REPO_ROOT
from mytrader.models import Bar
from mytrader.portfolio.calendar import xnys
from mytrader.providers.alpaca import SIP_RECENT_CUTOFF
from mytrader.providers.base import BarProvider

log = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")
CHUNK = 100  # symbols per provider request
_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,15}$")
_TF_RE = re.compile(r"^(\d+)\s*(min|minute|h|hour|d|day|w|week|mo|month)s?$", re.IGNORECASE)
_SAFE_TF = re.compile(r"^[A-Za-z0-9]{1,12}$")
_SCHEMA = pa.schema([
    ("ts", pa.timestamp("us", tz="UTC")),
    ("open", pa.string()), ("high", pa.string()), ("low", pa.string()), ("close", pa.string()),
    ("volume", pa.int64()),
])


def default_root() -> Path:
    """Under the repo's git-ignored data/, never relative to the working directory."""
    return REPO_ROOT / "data" / "bars"


def _utc(ts: datetime) -> datetime:
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)


@dataclass
class _Stored:
    bars: list[Bar]
    cov_start: datetime  # the file holds every bar in [cov_start, cov_end]
    cov_end: datetime


class BarCache:
    def __init__(
        self, root: Path, provider: BarProvider, *, clock: Callable[[], datetime] | None = None
    ) -> None:
        self._root = Path(root)
        self._provider = provider
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    # --- completed-data boundary -------------------------------------------------------
    def _final_until(self, timeframe: str) -> datetime:
        """The latest bar start (inclusive) whose bar is complete and past the 16 minute SIP lag.
        Intraday: ts + bar length <= now - 16 min. Daily: the whole session, by the XNYS close
        (so half days work), must be over by 16 minutes; every day of an unfinished session is
        left out. Weeks and months add their length on top of the daily rule."""
        now = _utc(self._clock())
        safe = now - SIP_RECENT_CUTOFF
        m = _TF_RE.match(timeframe)
        if not m:
            return datetime.min.replace(tzinfo=timezone.utc)  # unknown timeframe: cache nothing
        n, unit = int(m.group(1)), m.group(2).lower()
        if unit in ("min", "minute"):
            return safe - timedelta(minutes=n)
        if unit in ("h", "hour"):
            return safe - timedelta(hours=n)
        day = now.astimezone(NY).date()
        cal = xnys()
        unfinished = cal.date_to_session(day.isoformat(), direction="next")
        if unfinished.date() == day:
            close = cal.session_close(unfinished).to_pydatetime()
            if close + SIP_RECENT_CUTOFF <= now:
                unfinished = cal.next_session(unfinished)
        start = datetime.combine(unfinished.date(), time(0), tzinfo=NY).astimezone(timezone.utc)
        final = start - timedelta(microseconds=1)
        if unit in ("d", "day"):
            return final - timedelta(days=n - 1) if n > 1 else final
        return final - timedelta(days=(7 if unit in ("w", "week") else 31) * n)

    # --- files -------------------------------------------------------------------------
    def _path(self, symbol: str, timeframe: str) -> Path | None:
        if not _SAFE.match(symbol) or not _SAFE_TF.match(timeframe):
            return None
        return self._root / timeframe / f"{symbol}.parquet"

    def _read(self, symbol: str, timeframe: str) -> _Stored | None:
        """None for no file or a damaged one (which is then simply refetched)."""
        path = self._path(symbol, timeframe)
        if path is None or not path.is_file():
            return None
        try:
            table = pq.read_table(path)
            meta = table.schema.metadata or {}
            cov_start = datetime.fromisoformat(meta[b"cov_start"].decode())
            cov_end = datetime.fromisoformat(meta[b"cov_end"].decode())
            cols = table.to_pydict()
            bars = [
                Bar(symbol, _utc(ts), Decimal(o), Decimal(h), Decimal(lo), Decimal(c), int(v))
                for ts, o, h, lo, c, v in zip(
                    cols["ts"], cols["open"], cols["high"], cols["low"], cols["close"],
                    cols["volume"], strict=True,
                )
            ]
            return _Stored(bars, _utc(cov_start), _utc(cov_end))
        except Exception:  # noqa: BLE001 - any damage means a miss
            log.warning("Bar cache file for %s %s is unreadable; refetching", symbol, timeframe)
            return None

    def _write(self, symbol: str, timeframe: str, stored: _Stored) -> None:
        path = self._path(symbol, timeframe)
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        table = pa.table(
            {
                "ts": [b.ts for b in stored.bars],
                "open": [str(b.open) for b in stored.bars],
                "high": [str(b.high) for b in stored.bars],
                "low": [str(b.low) for b in stored.bars],
                "close": [str(b.close) for b in stored.bars],
                "volume": [b.volume for b in stored.bars],
            },
            schema=_SCHEMA,
        ).replace_schema_metadata({
            "cov_start": stored.cov_start.isoformat(), "cov_end": stored.cov_end.isoformat(),
        })
        handle, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{symbol}-", suffix=".tmp")
        os.close(handle)
        try:
            pq.write_table(table, temp)
            os.replace(temp, path)
        except BaseException:
            try:
                os.unlink(temp)
            except FileNotFoundError:
                pass
            raise

    # --- public ------------------------------------------------------------------------
    async def get(
        self, symbols: list[str], timeframe: str, start: datetime, end: datetime
    ) -> dict[str, list[Bar]]:
        """Bars with start <= ts <= end per symbol; symbols with none are left out.

        A file's coverage is one closed range [cov_start, cov_end] holding every bar in it, and
        it only grows by fetching a range that touches it, so it can't claim bars it lacks."""
        start, end = _utc(start), _utc(end)
        final = self._final_until(timeframe)
        stored: dict[str, _Stored | None] = {}
        plan: dict[str, list[tuple[datetime, datetime]]] = {}
        for sym in dict.fromkeys(symbols):
            have = await asyncio.to_thread(self._read, sym, timeframe)
            stored[sym] = have
            if have is None:
                plan[sym] = [(start, end)]
                continue
            ranges = []
            if start < have.cov_start:
                # through cov_start even if end is earlier, so the file stays contiguous
                ranges.append((start, have.cov_start))
            if end > have.cov_end:
                ranges.append((have.cov_end, end))
            plan[sym] = ranges

        # one provider request per distinct range, in chunks of 100 symbols
        by_range: dict[tuple[datetime, datetime], list[str]] = {}
        for sym, ranges in plan.items():
            for r in ranges:
                by_range.setdefault(r, []).append(sym)
        fetched: dict[str, dict[datetime, Bar]] = {}
        for (s, e), syms in by_range.items():
            for i in range(0, len(syms), CHUNK):
                got = await self._provider.get_bars(syms[i : i + CHUNK], timeframe, s, e)
                for sym, rows in got.items():
                    slot = fetched.setdefault(sym, {})
                    for b in rows:
                        slot[_utc(b.ts)] = b

        out: dict[str, list[Bar]] = {}
        for sym in dict.fromkeys(symbols):
            have = stored[sym]
            new = fetched.get(sym, {})
            self._remember(sym, timeframe, have, new, plan[sym], final)
            merged: dict[datetime, Bar] = {b.ts: b for b in have.bars} if have else {}
            merged.update(new)
            rows = [merged[t] for t in sorted(merged) if start <= t <= end]
            if rows:
                out[sym] = rows
        return out

    def _remember(
        self, sym: str, timeframe: str, have: _Stored | None, new: dict[datetime, Bar],
        ranges: list[tuple[datetime, datetime]], final: datetime,
    ) -> None:
        """Write completed bars (ts <= final) and widen coverage by the fetched ranges, clipped
        to final. Each range touches the existing coverage, so the result stays contiguous."""
        clipped = [(s, min(e, final)) for s, e in ranges if s <= final]
        if not clipped:
            return
        cov_start = min([s for s, _ in clipped] + ([have.cov_start] if have else []))
        cov_end = max([e for _, e in clipped] + ([have.cov_end] if have else []))
        kept = {b.ts: b for b in have.bars} if have else {}
        added = {t: b for t, b in new.items() if t <= final}
        if have is None and not added:
            return  # absence is the record
        if have is not None and not added and (cov_start, cov_end) == (have.cov_start, have.cov_end):
            return
        kept.update(added)
        self._write(sym, timeframe, _Stored([kept[t] for t in sorted(kept)], cov_start, cov_end))
