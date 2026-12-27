from datetime import date, datetime
from types import SimpleNamespace

import discord
import pytest
from conftest import GUILD, message
from fakes import FakeBot, FakeInteraction, FakeMember

from recapbot.cogs import server_recap as module
from recapbot.cogs.server_recap import ServerRecap
from recapbot.cogs.settings import Settings
from recapbot.periods import last_finished, recent
from recapbot.stats import build_server_recap


@pytest.mark.parametrize(
    "schedule, now, start, end, label",
    [
        ("weekly", "2026-12-28 09:00", "2026-12-21", "2026-12-27", "Dec 21 to Dec 27, 2026"),  # Monday, ready
        ("weekly", "2026-12-28 08:59", "2026-12-14", "2026-12-20", "Dec 14 to Dec 20, 2026"),  # not ready yet
        ("weekly", "2026-12-27 23:00", "2026-12-14", "2026-12-20", "Dec 14 to Dec 20, 2026"),  # Sunday
        ("weekly", "2027-01-06 12:00", "2026-12-28", "2027-01-03", "Dec 28 to Jan 3, 2027"),
        ("monthly", "2027-01-01 09:00", "2026-12-01", "2026-12-31", "December 2026"),
        ("monthly", "2027-01-01 08:59", "2026-11-01", "2026-11-30", "November 2026"),
        ("monthly", "2028-03-15 12:00", "2028-02-01", "2028-02-29", "February 2028"),
    ],
)
def test_last_finished(schedule, now, start, end, label):
    period = last_finished(schedule, datetime.fromisoformat(now))
    assert (period.start, period.end, period.label) == (date.fromisoformat(start), date.fromisoformat(end), label)


async def test_build_server_recap(db):
    today = date(2026, 12, 27)
    assert await build_server_recap(db, GUILD, recent("month", today)) is None
    await db.record_messages(
        GUILD,
        [
            message("pizza", day="2026-12-20"),
            message("pizza game", day="2026-12-21"),
            message("the pizza", user=11, day="2026-12-21"),
        ],
    )
    recap = await build_server_recap(db, GUILD, recent("month", today))
    assert recap.totals.messages == 3
    assert recap.top_words == [("pizza", 3), ("game", 1)]
    assert recap.top_people == [(10, 2), (11, 1)]
    assert recap.people == 2
    assert recap.busiest_day == date(2026, 12, 21)


class RecapChannel:
    def __init__(self):
        self.posts, self.broken = [], False

    async def send(self, content, file):
        if self.broken:
            raise discord.DiscordException
        self.posts.append(file.filename)


@pytest.fixture
async def recaps(db, monkeypatch):
    channel = RecapChannel()
    guild = SimpleNamespace(
        id=GUILD, name="Test", icon=None, get_channel={5: channel}.get, get_member=lambda id: FakeMember(id, "Alex")
    )
    cog = ServerRecap(FakeBot(db, guild))
    cog.bot.cogs["Tracking"] = SimpleNamespace(caught_up={GUILD})
    cog.channel = channel
    cog.set_time = lambda text: monkeypatch.setattr(module, "local_now", lambda _: datetime.fromisoformat(text))
    await db.update_settings(
        GUILD, recap_schedule="weekly", recap_channel_id=5, last_recap="Dec 14 to Dec 20, 2026"
    )
    await db.record_messages(GUILD, [message("pizza", day="2026-12-22")])
    return cog


async def test_posts_once_when_due(recaps):
    recaps.set_time("2026-12-28 08:50")
    await recaps.post_scheduled()
    assert recaps.channel.posts == []
    for time in ("2026-12-28 09:00", "2026-12-28 09:10", "2026-12-30 12:00"):
        recaps.set_time(time)
        await recaps.post_scheduled()
    assert recaps.channel.posts == ["server_recap.png"]


async def test_waits_until_missed_messages_are_counted(recaps):
    recaps.set_time("2026-12-28 09:00")
    recaps.bot.get_cog("Tracking").caught_up.clear()
    await recaps.post_scheduled()
    assert recaps.channel.posts == []


async def test_tries_again_if_posting_fails(recaps):
    recaps.set_time("2026-12-28 09:00")
    recaps.channel.broken = True
    await recaps.post_scheduled()
    recaps.channel.broken = False
    await recaps.post_scheduled()
    assert recaps.channel.posts == ["server_recap.png"]


async def test_quiet_weeks_and_missing_channels_post_nothing(db, recaps):
    recaps.set_time("2027-01-11 09:00")
    await recaps.post_scheduled()
    recaps.set_time("2026-12-28 09:00")
    await db.update_settings(GUILD, recap_channel_id=404)
    await recaps.post_scheduled()
    await db.update_settings(GUILD, recap_channel_id=5, recap_schedule="off")
    await recaps.post_scheduled()
    assert recaps.channel.posts == []


async def test_server_recap_command(recaps):
    recaps.set_time("2026-12-28 09:00")
    call = FakeInteraction(GUILD, FakeMember(10), recaps.bot.guilds[0])
    await recaps.serverrecap.callback(recaps, call)
    assert call.reply.file.filename == "server_recap.png"


async def test_turning_on_recaps(db):
    def channel(**permissions):
        fake = discord.TextChannel.__new__(discord.TextChannel)
        fake.id = 5
        return fake, discord.Permissions(**permissions)

    async def configure(schedule, **permissions):
        fake, allowed = channel(**permissions)
        call = FakeInteraction(GUILD, FakeMember(10), SimpleNamespace(me=None))
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(discord.TextChannel, "permissions_for", lambda *_: allowed)
            await Settings.recaps.callback(Settings(SimpleNamespace(db=db)), call, schedule, fake)
        return call.reply.content

    assert "can't post there" in await configure("weekly", view_channel=True, send_messages=True)
    assert (await db.settings(GUILD)).recap_schedule == "off"
    assert "every Monday" in await configure("weekly", view_channel=True, send_messages=True, attach_files=True)
    settings = await db.settings(GUILD)
    assert (settings.recap_schedule, settings.recap_channel_id) == ("weekly", 5)
    assert settings.last_recap is not None, "turning it on shouldn't post right away"
    assert "off" in await configure("off")
    assert (await db.settings(GUILD)).recap_schedule == "off"
