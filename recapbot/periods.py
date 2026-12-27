"""The stretch of time a recap covers."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

PeriodName = Literal["week", "month", "year", "all time"]
LENGTHS = {"week": 7, "month": 30, "year": 365}


@dataclass(frozen=True)
class Period:
    label: str
    start: date | None  # None means since the beginning
    end: date


def local_now(timezone: str) -> datetime:
    return datetime.now(ZoneInfo(timezone))


def recent(name: PeriodName, today: date) -> Period:
    """The last 7, 30, or 365 days, so a recap is never empty just because a new month started."""
    if name == "all time":
        return Period("All time", None, today)
    days = LENGTHS[name]
    return Period(f"Last {days} days", today - timedelta(days=days - 1), today)
