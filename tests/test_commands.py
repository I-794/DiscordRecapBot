from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from conftest import GUILD, message
from fakes import FakeInteraction, FakeMember

from recapbot.cogs.leaderboard import Leaderboard
from recapbot.cogs.privacy import ConfirmDelete, Privacy
from recapbot.cogs.recap import Recap
from recapbot.cogs.settings import Settings, shorten
from recapbot.db import Totals

ALEX, SAM = FakeMember(10, "Alex"), FakeMember(11, "Sam_*bold*")
TODAY = datetime.now(timezone.utc).date().isoformat()


def interaction(user=ALEX):
    members = {member.id: member for member in (ALEX, SAM)}
    return FakeInteraction(GUILD, user, SimpleNamespace(get_member=members.get))


@pytest.fixture
async def bot(db):
    await db.record_messages(
        GUILD,
        [message("pizza pizza time", day=TODAY), message("pizza", user=11, day=TODAY), message("hi", user=11, day=TODAY)],
    )
    return SimpleNamespace(db=db)


async def run(cog, command, *args, user=ALEX, **kwargs):
    call = interaction(user)
    await getattr(cog, command).callback(cog, call, *args, **kwargs)
    return call.reply


async def test_recap_sends_a_card(bot):
    assert (await run(Recap(bot), "recap")).file.filename == "recap.png"
    assert (await run(Recap(bot), "recap", SAM, "all time")).file.filename == "recap.png"


async def test_recap_without_a_card(bot):
    assert "Bots" in (await run(Recap(bot), "recap", FakeMember(5, bot=True))).content
    assert "haven't counted" in (await run(Recap(bot), "recap", FakeMember(12))).content
    await bot.db.opt_out(GUILD, SAM.id)
    assert "opted out" in (await run(Recap(bot), "recap", SAM)).content
    assert "privacy optin" in (await run(Recap(bot), "recap", user=SAM)).content
    assert "opted out" in (await run(Recap(bot), "topwords", SAM)).content


async def test_topwords(bot):
    assert (await run(Recap(bot), "topwords")).embed.description == "1. **pizza** 2\n2. **time** 1"


async def test_leaderboards(bot):
    board = Leaderboard(bot)
    assert (await run(board, "stats")).embed.description == (
        "1. **Sam\\_\\*bold\\*** 2 messages\n2. **Alex** 1 message"
    )
    assert (await run(board, "stats", "words")).embed.description.startswith("1. **Alex** 3 words")
    assert "1 day" in (await run(board, "stats", "streak")).embed.description
    assert (await run(board, "word", "PIZZA!")).embed.description.startswith("1. **Alex** 2 times")
    assert "Nobody" in (await run(board, "word", "unused")).content


async def test_word_leaderboard_refuses_bad_input(bot):
    await bot.db.set_word_hidden(GUILD, "pizza", True)
    assert "hidden" in (await run(Leaderboard(bot), "word", "pizza")).content
    assert "one word" in (await run(Leaderboard(bot), "word", "two words")).content
    assert "one word" in (await run(Leaderboard(bot), "word", "!!!")).content


async def test_privacy_commands(bot):
    privacy = Privacy(bot)
    assert "1 message and 3 words" in (await run(privacy, "info")).content
    await run(privacy, "optout")
    assert await bot.db.opted_out_users(GUILD) == {ALEX.id}
    assert "opted out" in (await run(privacy, "info")).content
    await run(privacy, "optin")
    assert await bot.db.opted_out_users(GUILD) == set()


async def test_delete_only_happens_after_confirming(bot):
    reply = await run(Privacy(bot), "delete")
    assert isinstance(reply.view, ConfirmDelete) and reply.ephemeral
    assert (await bot.db.totals(GUILD, ALEX.id, None, datetime.max)).messages == 1
    await reply.view.confirm.callback(interaction())
    assert await bot.db.totals(GUILD, ALEX.id, None, datetime.max) == Totals()


async def test_settings(bot):
    settings = Settings(bot)
    channel = SimpleNamespace(id=77, mention="<#77>")
    await run(settings, "timezone", "America/Chicago")
    assert "don't know" in (await run(settings, "timezone", "Narnia")).content
    await run(settings, "ignore", channel)
    await run(settings, "hideword", "Pizza!")
    assert "one word" in (await run(settings, "hideword", "two words")).content

    shown = {field.name: field.value for field in (await run(settings, "show")).embed.fields}
    assert shown["Timezone"] == "America/Chicago"
    assert shown["Ignored channels"] == "<#77>"
    assert shown["Hidden words"] == "||pizza||"

    await run(settings, "unignore", channel)
    await run(settings, "unhideword", "pizza")
    assert await bot.db.ignored_channels(GUILD) == set()
    assert await bot.db.hidden_words(GUILD) == frozenset()


async def test_timezone_suggestions(bot):
    suggestions = await Settings(bot).suggest_timezones(interaction(), "new york")
    assert [choice.value for choice in suggestions] == ["America/New_York"]
    assert len(await Settings(bot).suggest_timezones(interaction(), "")) == 25


def test_shorten_cuts_between_items():
    assert shorten("a, b") == "a, b"
    assert shorten("aaa, bbb, ccc", limit=9) == "aaa, and more"
