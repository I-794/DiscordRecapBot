from types import SimpleNamespace

import discord
import pytest
from discord import app_commands
from fakes import discord_message

from recapbot.bot import RecapBot
from recapbot.history import is_ignored, to_new_message


@pytest.fixture
async def bot(db):
    async with RecapBot(db) as bot:
        await bot.load_cogs()
        yield bot


async def test_every_command_is_valid_and_server_only(bot):
    commands = bot.tree.get_commands()
    assert commands
    for command in commands:
        payload = command.to_dict(bot.tree)
        assert payload["contexts"] == [0], f"/{command.name} should only work in servers"


@pytest.mark.parametrize("group", ["config", "import"])
async def test_admin_commands_need_manage_server(bot, group):
    command = bot.tree.get_command(group).commands[0]
    admin = SimpleNamespace(permissions=discord.Permissions(manage_guild=True))
    member = SimpleNamespace(permissions=discord.Permissions.none())
    assert await command._check_can_run(admin)
    with pytest.raises(app_commands.MissingPermissions):
        await command._check_can_run(member)


def test_only_real_messages_from_people_are_counted():
    message = discord_message()
    assert to_new_message(message).counts.total_words == 2
    message.type = discord.MessageType.reply
    assert to_new_message(message) is not None
    message.type = discord.MessageType.new_member
    assert to_new_message(message) is None
    assert to_new_message(discord_message(bot=True)) is None
    webhook = discord_message()
    webhook.webhook_id = 5
    assert to_new_message(webhook) is None


def test_ignoring_a_category_ignores_its_channels():
    channel = SimpleNamespace(id=1, category_id=2)
    assert not is_ignored(channel, set())
    assert not is_ignored(channel, {3})
    assert is_ignored(channel, {1})
    assert is_ignored(channel, {2})
