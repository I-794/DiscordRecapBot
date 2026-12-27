from datetime import date, timedelta

import pytest
from conftest import GUILD, message

from recapbot.db import Totals
from recapbot.periods import recent
from recapbot.stats import build_recap, find_signatures, longest_streak, top_words
from recapbot.titles import pick_title

TODAY = date(2026, 12, 27)


def days_ago(*numbers):
    return [TODAY - timedelta(days=n) for n in numbers]


@pytest.mark.parametrize(
    "days, expected",
    [([], 0), (days_ago(0), 1), (days_ago(9, 8, 7, 3, 2), 3), (days_ago(1, 2, 2, 1), 2), (days_ago(25, 26, 27, 28), 4)],
)
def test_longest_streak(days, expected):
    assert longest_streak(days) == expected


def test_recent_periods():
    week = recent("week", TODAY)
    assert (week.start, week.end) == (date(2026, 12, 21), TODAY)
    assert recent("all time", TODAY).start is None


def test_signature_compares_rates_not_counts():
    # I say "game" the most, but so does everyone. "yeet" is the one that's really mine.
    words = [("game", 50, 550), ("yeet", 20, 30), ("the", 90, 95), ("typo", 2, 2)]
    best = find_signatures(words, my_total=1000, server_total=11_000, hidden=frozenset())[0]
    assert best.word == "yeet"
    assert best.ratio == pytest.approx(20)


def test_signature_nobody_else_says():
    assert find_signatures([("yeet", 20, 20)], 1000, 11_000, frozenset())[0].ratio is None


def test_no_signature_when_hidden_or_not_enough_to_compare():
    words = [("yeet", 20, 20)]
    assert find_signatures(words, 1000, 11_000, frozenset({"yeet"})) == []
    assert find_signatures(words, 1000, 1000, frozenset()) == []
    assert find_signatures([("game", 10, 110)], 1000, 11_000, frozenset()) == []


@pytest.mark.parametrize(
    "expected, changes",
    [
        ("The Newcomer", {"totals": Totals(messages=49, words=300)}),
        ("The Regular", {}),
        ("The Night Owl", {"by_hour": {2: 60, 15: 40}}),
        ("The Early Bird", {"by_hour": {6: 60, 15: 40}}),
        ("The Yapper", {"active_days": 1}),
        ("The Novelist", {"totals": Totals(messages=100, words=3000)}),
        ("The One-Word Wonder", {"totals": Totals(messages=100, words=120)}),
        ("The Question Master", {"totals": Totals(messages=100, words=600, questions=50)}),
        ("The Caps Lock Warrior", {"totals": Totals(messages=100, words=600, all_caps=40)}),
        ("The Emoji Addict", {"totals": Totals(messages=100, words=600, emojis=200)}),
        ("The Streak Master", {"streak": 20}),
    ],
)
def test_titles(expected, changes):
    normal = {"totals": Totals(messages=100, words=600), "by_hour": {15: 100}, "active_days": 20, "streak": 3}
    assert pick_title(**normal | changes).name == expected


def test_title_with_only_emojis_or_images_does_not_crash():
    pick_title(Totals(messages=100, words=0), {15: 100}, 10, 1)


async def test_top_words_skip_filler_and_hidden_words(db):
    await db.record_messages(GUILD, [message("the the the pizza pizza secret game")])
    await db.set_word_hidden(GUILD, "secret", True)
    assert await top_words(db, GUILD, 10, recent("all time", TODAY), 10) == [("pizza", 2), ("game", 1)]


async def test_build_recap(db):
    await db.record_messages(GUILD, [message("yeet yeet", day=f"2026-12-{day}", hour=20) for day in range(20, 26)])
    await db.record_messages(GUILD, [message("pizza " * 50, user=11) for _ in range(10)])
    await db.record_messages(GUILD, [message("ancient", day="2020-01-01")])
    recap = await build_recap(db, GUILD, 10, recent("month", TODAY))
    assert recap.totals.messages == 6
    assert recap.top_words == [("yeet", 12)]
    assert recap.signatures[0].word == "yeet"
    assert (recap.streak, recap.peak_hour) == (6, 20)
    assert await build_recap(db, GUILD, 99, recent("month", TODAY)) is None
