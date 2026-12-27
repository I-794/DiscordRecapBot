import asyncio
from datetime import date

import pytest
from conftest import GUILD, message

from recapbot.db import GuildSettings, Totals

ALL = (None, date.max)


async def test_messages_add_up(db):
    assert await db.record_messages(GUILD, [message("pizza pizza time"), message("WHERE IS THE PIZZA?")]) == 2
    assert await db.record_messages(GUILD, [message("pizza")]) == 1
    assert await db.totals(GUILD, 10, *ALL) == Totals(messages=3, words=8, questions=1, all_caps=1, emojis=0)
    assert (await db.words(GUILD, 10, *ALL))[0] == ("pizza", 4)


async def test_same_message_is_only_counted_once(db):
    first = message("pizza", id=5)
    assert await db.record_messages(GUILD, [first, first]) == 1
    assert await db.record_messages(GUILD, [first]) == 0
    assert (await db.totals(GUILD, 10, *ALL)).messages == 1


async def test_servers_are_separate(db):
    await db.record_messages(GUILD, [message()])
    assert await db.totals(2, None, *ALL) == Totals()


async def test_days_and_hours_use_the_server_timezone(db):
    await db.update_settings(GUILD, timezone="America/New_York")
    await db.record_messages(GUILD, [message(day="2026-12-02", hour=3)])
    assert await db.messages_by_day(GUILD, 10, *ALL) == {date(2026, 12, 1): 1}
    assert await db.messages_by_hour(GUILD, 10, *ALL) == {22: 1}


async def test_date_range_includes_both_ends(db):
    await db.record_messages(GUILD, [message(day=f"2026-12-0{n}") for n in range(1, 6)])
    assert (await db.totals(GUILD, 10, date(2026, 12, 2), date(2026, 12, 4))).messages == 3


async def test_words_vs_server(db):
    await db.record_messages(GUILD, [message("pizza pizza pizza once"), message("pizza", user=11)])
    assert await db.words_vs_server(GUILD, 10, *ALL, min_uses=2) == [("pizza", 3, 4)]


async def test_rankings(db):
    await db.record_messages(GUILD, [message("pizza pizza"), message("pizza a b c", user=11), message("hi", user=11)])
    assert await db.top_users(GUILD, "messages", *ALL, limit=5) == [(11, 2), (10, 1)]
    assert await db.top_users(GUILD, "words", *ALL, limit=1) == [(11, 5)]
    assert await db.top_users_for_word(GUILD, "pizza", *ALL, limit=5) == [(10, 2), (11, 1)]
    with pytest.raises(ValueError):
        await db.top_users(GUILD, "user_id; DROP TABLE activity", *ALL, limit=5)


async def test_opting_out_stops_counting_and_hides_stats(db):
    await db.record_messages(GUILD, [message("pizza"), message("pizza", user=11)])
    await db.opt_out(GUILD, 10)
    missed = message("while opted out")
    assert await db.record_messages(GUILD, [missed]) == 0
    assert (await db.totals(GUILD, 10, *ALL)).messages == 1
    assert await db.top_users(GUILD, "messages", *ALL, limit=5) == [(11, 1)]
    assert await db.top_users_for_word(GUILD, "pizza", *ALL, limit=5) == [(11, 1)]
    assert set(await db.active_days(GUILD, *ALL)) == {11}

    await db.opt_in(GUILD, 10)
    assert await db.record_messages(GUILD, [missed]) == 0, "an import must not count messages sent while opted out"
    assert await db.record_messages(GUILD, [message()]) == 1


async def test_deleted_stats_do_not_come_back(db):
    old = message("pizza")
    await db.record_messages(GUILD, [old, message("pizza", user=11)])
    await db.opt_out(GUILD, 10, delete=True)
    assert await db.totals(GUILD, 10, *ALL) == Totals()
    assert await db.words(GUILD, 10, *ALL) == []
    assert (await db.totals(GUILD, 11, *ALL)).messages == 1
    assert await db.record_messages(GUILD, [old]) == 0
    await db.opt_in(GUILD, 10)
    assert await db.record_messages(GUILD, [old]) == 0


async def test_removing_a_server_deletes_its_data_but_keeps_opt_outs(db):
    for guild in (GUILD, 2):
        await db.record_messages(guild, [message()])
        await db.update_settings(guild, timezone="Asia/Tokyo")
    await db.opt_out(GUILD, 10)
    await db.delete_server(GUILD)
    assert await db.totals(GUILD, None, *ALL) == Totals()
    assert await db.settings(GUILD) == GuildSettings()
    assert await db.opted_out_users(GUILD) == {10}
    assert (await db.totals(2, None, *ALL)).messages == 1


async def test_failed_write_leaves_nothing_behind(db):
    broken = message()
    object.__setattr__(broken, "created_at", None)
    good = message()
    with pytest.raises(AttributeError):
        await db.record_messages(GUILD, [good, broken])
    assert await db.record_messages(GUILD, [good]) == 1


async def test_cancelled_write_does_not_break_the_database(db):
    for delay in range(12):
        task = asyncio.create_task(db.record_messages(GUILD, [message() for _ in range(20)]))
        for _ in range(delay):
            await asyncio.sleep(0.0005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
            raise asyncio.CancelledError  # it finished before we could cancel it
        assert await db.record_messages(GUILD, [message()]) == 1


async def test_settings(db):
    assert await db.settings(GUILD) == GuildSettings()
    await db.update_settings(GUILD, timezone="Asia/Tokyo", recap_schedule="weekly")
    settings = await db.settings(GUILD)
    assert (settings.timezone, settings.recap_schedule, settings.recap_channel_id) == ("Asia/Tokyo", "weekly", None)
    with pytest.raises(ValueError):
        await db.update_settings(GUILD, nonsense=1)
