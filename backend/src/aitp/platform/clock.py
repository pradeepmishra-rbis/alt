"""The only source of time. Seeding moves it back so history runs through the real workflow."""

from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

_offset = timedelta(0)


def now() -> datetime:
    return datetime.now(UTC) + _offset


def today() -> date:
    return now().date()


def advance(delta: timedelta) -> None:
    global _offset
    _offset += delta


@contextmanager
def shifted(delta: timedelta):
    global _offset
    before = _offset
    _offset = delta
    try:
        yield
    finally:
        _offset = before


def add_business_days(start: datetime, days: int) -> datetime:
    current = start
    while days > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            days -= 1
    return current
