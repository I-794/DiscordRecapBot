import io
from dataclasses import replace

import pytest
from PIL import Image

from recapbot.cards import can_draw, draw_recap, drawable_name, format_hour, short_number
from recapbot.db import Totals
from recapbot.periods import Period
from recapbot.stats import Recap, Signature
from recapbot.titles import Title

RECAP = Recap(
    period=Period("All time", None, None),
    totals=Totals(messages=12_345_678, words=999_999),
    title=Title("The Regular", "A little bit of everything", "#338ced"),
    top_words=[("w" * 30, 5000), ("\u4f60\u597d", 4000), ("short", 1)],
    signatures=[Signature("\u4f60\u597d", 9, None), Signature("m" * 30, 9, 1234.5)],
    streak=1,
    peak_hour=0,
)


def png(size, mode="RGBA"):
    output = io.BytesIO()
    Image.new(mode, size, None).save(output, "PNG")
    return output.getvalue()


@pytest.mark.parametrize("picture", [None, png((256, 256)), png((40, 90), "L"), png((256, 256), "P")])
def test_draws_a_card(picture):
    with Image.open(io.BytesIO(draw_recap(RECAP, "Alex", picture))) as card:
        assert card.size == (2400, 1350)


def test_draws_a_card_with_no_words():
    assert draw_recap(replace(RECAP, top_words=[], signatures=[]), "Alex", None)


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Alex", "Alex"),
        ("\U0001d4d0\U0001d4f5\U0001d4ee\U0001d501", "Alex"),
        ("\U0001f525 Alex \U0001f525", "Alex"),
        ("\U0001f525\U0001f525", "username"),
        ("...", "username"),
        ("\u041c\u0438\u0448\u0430", "\u041c\u0438\u0448\u0430"),
    ],
)
def test_drawable_name(name, expected):
    assert drawable_name(name, "username") == expected


def test_can_draw():
    assert can_draw("caf\u00e9")
    assert can_draw("\u043f\u0440\u0438\u0432\u0435\u0442")
    assert not can_draw("\u4f60\u597d")


def test_number_and_hour_formats():
    assert [format_hour(h) for h in (0, 9, 12, 23)] == ["12 AM", "9 AM", "12 PM", "11 PM"]
    assert [short_number(n) for n in (7, 12345, 1_250_000)] == ["7", "12,345", "1.2M"]
