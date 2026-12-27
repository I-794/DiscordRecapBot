"""The stretch of time a recap covers."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

PeriodName = Literal["week", "month", "year", "all time"]
Schedule = Literal["weekly", "monthly"]
LENGTHS = {"week": 7, "month": 30, "year": 365}
POST_HOUR = 9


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


def last_finished(schedule: Schedule, now: datetime) -> Period:
    """The latest full week (Monday to Sunday) or month that's ready to post.

    A recap is ready at 9 AM on the day after it ends, so before then this returns the one before it.
    """
    today = (now - timedelta(hours=POST_HOUR)).date()
    if schedule == "weekly":
        end = today - timedelta(days=today.weekday() + 1)
        start = end - timedelta(days=6)
        return Period(f"{format_day(start)} to {format_day(end)}, {end.year}", start, end)
    end = today.replace(day=1) - timedelta(days=1)
    return Period(f"{end:%B %Y}", end.replace(day=1), end)


def format_day(day: date) -> str:
    return f"{day:%b} {day.day}"
