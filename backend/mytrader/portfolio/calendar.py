"""The NYSE session calendar, shared by the portfolio service and the goals tracker."""

import functools
from datetime import date

import exchange_calendars


@functools.cache
def xnys() -> exchange_calendars.ExchangeCalendar:
    return exchange_calendars.get_calendar("XNYS")


def sessions_between(first: date, last: date) -> list[date]:
    """NYSE sessions from first to last inclusive."""
    if last < first:
        return []
    return [s.date() for s in xnys().sessions_in_range(first.isoformat(), last.isoformat())]
