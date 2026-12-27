"""Works out the interesting numbers from the raw counts."""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from .counting import is_interesting
from .db import Database, Totals
from .periods import Period
from .titles import Title, pick_title

SIGNATURE_MIN_USES = 5
SIGNATURE_MIN_RATIO = 2
# With less chat than this from everyone else, comparing against them means nothing.
SIGNATURE_MIN_SERVER_WORDS = 200


@dataclass(frozen=True)
class Signature:
    word: str
    uses: int
    ratio: float | None  # how many times as often as everyone else, or None if nobody else says it


@dataclass(frozen=True)
class Recap:
    period: Period
    totals: Totals
    title: Title
    top_words: list[tuple[str, int]]
    signatures: list[Signature]  # best first
    streak: int
    peak_hour: int


@dataclass(frozen=True)
class ServerRecap:
    period: Period
    totals: Totals
    top_words: list[tuple[str, int]]
    top_people: list[tuple[int, int]]  # (user ID, messages)
    people: int
    busiest_day: date


def longest_streak(days: Iterable[date]) -> int:
    """The most days in a row."""
    days = set(days)
    best = 0
    for day in days:
        if day - timedelta(days=1) in days:
            continue  # not the start of a streak
        length = 1
        while day + timedelta(days=length) in days:
            length += 1
        best = max(best, length)
    return best


def find_signatures(
    words: list[tuple[str, int, int]], my_total: int, server_total: int, hidden: frozenset[str]
) -> list[Signature]:
    """Words this person says far more often than everyone else does.

    words is (word, my uses, whole server's uses). Rates are compared, not raw counts, so talking a
    lot isn't enough. Adding 1 to the others' count keeps rare words from winning by luck.
    """
    others_total = server_total - my_total
    if others_total < SIGNATURE_MIN_SERVER_WORDS:
        return []
    scored = []
    for word, mine, everyone in words:
        if mine < SIGNATURE_MIN_USES or not is_interesting(word, hidden):
            continue
        others = everyone - mine
        my_rate = mine / my_total
        careful_ratio = my_rate / ((others + 1) / others_total)
        if careful_ratio < SIGNATURE_MIN_RATIO:
            continue
        ratio = my_rate / (others / others_total) if others else None
        scored.append((mine * math.log(careful_ratio), Signature(word, mine, ratio)))
    scored.sort(key=lambda item: (-item[0], item[1].word))
    return [signature for _, signature in scored]


async def top_words(
    db: Database, guild_id: int, user_id: int | None, period: Period, limit: int
) -> list[tuple[str, int]]:
    hidden = await db.hidden_words(guild_id)
    words = await db.words(guild_id, user_id, period.start, period.end)
    return [(word, count) for word, count in words if is_interesting(word, hidden)][:limit]


async def build_recap(db: Database, guild_id: int, user_id: int, period: Period) -> Recap | None:
    """Everything on a personal card, or None if they have no messages in this period."""
    span = (period.start, period.end)
    totals = await db.totals(guild_id, user_id, *span)
    if not totals.messages:
        return None
    by_hour = await db.messages_by_hour(guild_id, user_id, *span)
    days = await db.messages_by_day(guild_id, user_id, *span)
    streak = longest_streak(days)
    server = await db.totals(guild_id, None, *span)
    compared = await db.words_vs_server(guild_id, user_id, *span, min_uses=SIGNATURE_MIN_USES)
    return Recap(
        period=period,
        totals=totals,
        title=pick_title(totals, by_hour, len(days), streak),
        top_words=await top_words(db, guild_id, user_id, period, limit=20),
        signatures=find_signatures(compared, totals.words, server.words, await db.hidden_words(guild_id))[:20],
        streak=streak,
        peak_hour=max(by_hour, key=lambda hour: (by_hour[hour], -hour)),
    )


async def build_server_recap(db: Database, guild_id: int, period: Period) -> ServerRecap | None:
    """Everything on a server card, or None if there are no messages in this period."""
    span = (period.start, period.end)
    totals = await db.totals(guild_id, None, *span)
    if not totals.messages:
        return None
    by_day = await db.messages_by_day(guild_id, None, *span)
    return ServerRecap(
        period=period,
        totals=totals,
        top_words=await top_words(db, guild_id, None, period, limit=20),
        top_people=await db.top_users(guild_id, "messages", *span, limit=5),
        people=await db.active_user_count(guild_id, *span),
        busiest_day=max(by_day, key=lambda day: (by_day[day], day)),
    )
