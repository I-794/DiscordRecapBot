from types import SimpleNamespace

import discord
import pytest
from conftest import GUILD

from recapbot.bot import RecapBot
from recapbot.history import is_ignored, to_new_message


@pytest.fixture
async def bot(db):
    bot = RecapBot(db)
    await bot.load_cogs()
    yield bot
    await bot.close()


def fake_message(**changes):
    fields = {
        "id": 1,
        "author": SimpleNamespace(id=10, bot=False),
        "webhook_id": None,
        "type": discord.MessageType.default,
        "created_at": discord.utils.utcnow(),
        "content": "hello world",
    }
    return SimpleNamespace(**fields | changes)


async def test_every_command_is_valid_and_server_only(bot):
    commands = bot.tree.get_commands()
    assert commands
    for command in commands:
        payload = command.to_dict(bot.tree)
        assert payload["contexts"] == [0], f"/{command.name} should only work in servers"


def test_only_real_messages_from_people_are_counted():
    assert to_new_message(fake_message()).counts.total_words == 2
    assert to_new_message(fake_message(type=discord.MessageType.reply)) is not None
    assert to_new_message(fake_message(author=SimpleNamespace(id=10, bot=True))) is None
    assert to_new_message(fake_message(webhook_id=5)) is None
    assert to_new_message(fake_message(type=discord.MessageType.new_member)) is None


def test_ignoring_a_category_ignores_its_channels():
    channel = SimpleNamespace(id=1, category_id=2)
    assert not is_ignored(channel, set())
    assert not is_ignored(channel, {3})
    assert is_ignored(channel, {1})
    assert is_ignored(channel, {2})
