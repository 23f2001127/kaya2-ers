"""Date helpers (T1.5). Internally time is float days relative to an anchor (usually as_of)."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta


def _d(x: date | datetime) -> date:
    return x.date() if isinstance(x, datetime) else x


def to_offset(d: date | datetime, anchor: date | datetime) -> float:
    return float((_d(d) - _d(anchor)).days)


def from_offset(offset: float, anchor: date | datetime) -> date:
    return _d(anchor) + timedelta(days=round(float(offset)))


def last_business_day_of_month(year: int, month: int) -> date:
    d = date(year, month, calendar.monthrange(year, month)[1])
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def add_business_days(d: date, n: int) -> date:
    step = 1 if n >= 0 else -1
    left = abs(n)
    while left:
        d += timedelta(days=step)
        if d.weekday() < 5:
            left -= 1
    return d


def parse_date(s: str | date) -> date:
    return s if isinstance(s, date) else date.fromisoformat(str(s)[:10])
