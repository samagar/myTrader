"""The NYSE session calendar, shared by the portfolio service and the goals tracker."""

import functools
from datetime import date, datetime
from zoneinfo import ZoneInfo

import exchange_calendars

NY = ZoneInfo("America/New_York")


@functools.cache
def xnys() -> exchange_calendars.ExchangeCalendar:
    return exchange_calendars.get_calendar("XNYS")


def sessions_between(first: date, last: date) -> list[date]:
    """NYSE sessions from first to last inclusive."""
    if last < first:
        return []
    return [s.date() for s in xnys().sessions_in_range(first.isoformat(), last.isoformat())]


def is_market_open(moment: datetime) -> bool:
    day = moment.astimezone(NY).date().isoformat()
    if not xnys().is_session(day):
        return False
    return xnys().session_open(day) <= moment < xnys().session_close(day)


def session_close(day: date) -> datetime | None:
    """The day's closing time, which is early on half days; None if the market is shut."""
    if not xnys().is_session(day.isoformat()):
        return None
    return xnys().session_close(day.isoformat()).to_pydatetime()


def next_sessions(day: date, count: int) -> list[date]:
    """The next `count` NYSE sessions strictly after `day`."""
    out, current = [], xnys().date_to_session(day.isoformat(), direction="previous")
    for _ in range(count):
        current = xnys().next_session(current)
        out.append(current.date())
    return out
