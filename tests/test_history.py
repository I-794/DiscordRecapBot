"""Importing old messages and catching up after being offline."""

import asyncio
from datetime import date, timedelta
from types import SimpleNamespace

import discord
import pytest
from conftest import GUILD
from fakes import FakeBot, FakeChannel, FakeGuild, FakeInteraction, FakeMember, discord_message, http_error

from recapbot.cogs import importer as importer_module
from recapbot.cogs.importer import Importer
from recapbot.cogs.tracking import SAFETY_MARGIN, Tracking
from recapbot.db import GuildSettings

NOW = discord.utils.utcnow()


def old_messages(amount, start=1):
    return [discord_message(id=start + n) for n in range(amount)]


async def counted(db):
    return (await db.totals(GUILD, None, None, date.max)).messages


# Import


@pytest.fixture
def channels():
    return [FakeChannel(1, old_messages(250)), FakeChannel(2, old_messages(30, start=1000))]


@pytest.fixture
async def importer(db, channels, monkeypatch):
    monkeypatch.setattr(importer_module, "RETRY_SECONDS", 0)
    cog = Importer(FakeBot(db, FakeGuild(GUILD, channels)))
    yield cog
    await cog.cog_unload()


async def run(cog, command):
    call = FakeInteraction(GUILD, FakeMember(10), cog.bot.guilds[0])
    await getattr(cog, command).callback(cog, call)
    return call.reply.content


async def finish(cog):
    await asyncio.gather(*cog.running.values())


async def test_import_counts_everything_once(db, importer):
    assert "Nothing has been imported" in await run(importer, "status")
    assert "started" in await run(importer, "start")
    assert "already running" in await run(importer, "start")
    await finish(importer)
    assert await counted(db) == 280
    assert "Read 280 messages so far. Finished 2 of 2 channels." in await run(importer, "status")

    await run(importer, "start")
    await finish(importer)
    assert await counted(db) == 280


async def test_import_does_not_recount_live_messages(db, importer, channels):
    tracking = Tracking(importer.bot)
    live = channels[0].messages[-1]
    live.guild, live.channel = importer.bot.guilds[0], channels[0]
    await tracking.on_message(live)
    assert await counted(db) == 1
    await run(importer, "start")
    await finish(importer)
    assert await counted(db) == 280


async def test_import_resumes_where_it_stopped(db, importer, channels):
    pause = asyncio.Event()
    original = db.record_messages

    async def slow_record(*args):
        result = await original(*args)
        if channels[0].given_out == 200:
            pause.set()
            await asyncio.sleep(60)
        return result

    db.record_messages = slow_record
    await run(importer, "start")
    await pause.wait()
    assert "paused" in await run(importer, "stop")
    assert "No import is running" in await run(importer, "stop")
    assert "paused" in await run(importer, "status")
    assert await counted(db) == 200

    db.record_messages = original
    await run(importer, "start")
    await finish(importer)
    assert await counted(db) == 280
    # Only the batch that was interrupted before its place was saved gets read again.
    assert channels[0].given_out == 200 + 150


async def test_import_continues_after_a_restart(db, importer):
    await db.update_settings(GUILD, import_state="running")
    await importer.on_ready()
    await finish(importer)
    assert await counted(db) == 280


async def test_import_retries_connection_problems(db, importer, channels):
    channels[0].error_after, channels[0].error = 150, http_error(discord.DiscordServerError, 503)
    await run(importer, "start")
    await finish(importer)
    assert await counted(db) == 280


async def test_import_gives_up_eventually(db, importer, channels):
    async def broken(**_):
        raise http_error(discord.DiscordServerError, 503)
        yield

    channels[0].history = broken
    await run(importer, "start")
    await finish(importer)
    assert "ran into a problem" in await run(importer, "status")


async def test_import_skips_channels_it_cannot_read(db, importer, channels):
    channels[0].error_after, channels[0].error = 0, http_error(discord.Forbidden, 403)
    channels.append(FakeChannel(3, old_messages(5, start=5000), readable=False))
    await db.set_channel_ignored(GUILD, 2, True)
    await run(importer, "start")
    await finish(importer)
    assert await counted(db) == 0
    assert (await db.settings(GUILD)).import_state == "done"


async def test_removing_the_bot_stops_the_import_and_deletes_everything(db, importer, channels):
    bot = importer.bot
    bot.cogs["Importer"] = importer
    guild = bot.guilds[0]
    await run(importer, "start")
    while not await counted(db):
        await asyncio.sleep(0)
    bot.guilds.clear()
    await Tracking(bot).on_guild_remove(guild)
    assert importer.running == {}
    assert await counted(db) == 0
    assert await db.settings(GUILD) == GuildSettings()


# Catching up


def message_from(minutes_ago, **changes):
    return discord_message(created_at=NOW - timedelta(minutes=minutes_ago), **changes)


@pytest.fixture
def tracking(db):
    channel = FakeChannel(1, [message_from(60), message_from(30), message_from(20)])
    cog = Tracking(FakeBot(db, FakeGuild(GUILD, [channel])))
    cog.connected = True
    cog.channel = channel
    return cog


async def marker(db):
    return (await db.settings(GUILD)).caught_up_to


async def test_new_server_does_not_count_old_messages(db, tracking):
    await tracking.keep_caught_up()
    assert await counted(db) == 0
    assert discord.utils.snowflake_time(await marker(db)) <= discord.utils.utcnow() - SAFETY_MARGIN


async def test_counts_messages_missed_while_offline(db, tracking):
    await db.update_settings(GUILD, caught_up_to=discord.utils.time_snowflake(NOW - timedelta(minutes=45)))
    await tracking.keep_caught_up()
    assert await counted(db) == 2
    await tracking.keep_caught_up()
    assert await counted(db) == 2


async def test_waits_while_disconnected(db, tracking):
    await db.update_settings(GUILD, caught_up_to=5)
    await tracking.on_disconnect()
    await tracking.keep_caught_up()
    assert await marker(db) == 5
    await tracking.on_resumed()
    await tracking.keep_caught_up()
    assert await counted(db) == 3
    assert await marker(db) > 5


async def test_marker_stays_put_if_catching_up_fails(db, tracking):
    await db.update_settings(GUILD, caught_up_to=5)
    tracking.channel.error_after, tracking.channel.error = 1, http_error(discord.DiscordServerError, 503)
    await tracking.keep_caught_up()
    assert await marker(db) == 5
    await tracking.keep_caught_up()
    assert await counted(db) == 3
    assert await marker(db) > 5


async def test_marker_stays_put_if_disconnected_while_catching_up(db, tracking):
    await db.update_settings(GUILD, caught_up_to=5)
    original = db.record_messages

    async def disconnect_midway(*args):
        await tracking.on_disconnect()
        return await original(*args)

    db.record_messages = disconnect_midway
    await tracking.keep_caught_up()
    assert await marker(db) == 5


async def test_live_tracking_skips_ignored_channels_and_dms(db, tracking):
    message = discord_message()
    message.guild, message.channel = None, SimpleNamespace(id=9)
    await tracking.on_message(message)
    message.guild, message.channel = tracking.bot.guilds[0], tracking.channel
    await db.set_channel_ignored(GUILD, 1, True)
    await tracking.on_message(message)
    assert await counted(db) == 0
    await db.set_channel_ignored(GUILD, 1, False)
    await tracking.on_message(message)
    assert await counted(db) == 1
