"""Counts messages as they come in."""

import logging

import discord
from discord.ext import commands

from ..bot import RecapBot
from ..history import is_ignored, to_new_message

log = logging.getLogger(__name__)


class Tracking(commands.Cog):
    def __init__(self, bot: RecapBot):
        self.bot = bot
        self.db = bot.db

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None:
            return
        new_message = to_new_message(message)
        if new_message is None or is_ignored(message.channel, await self.db.ignored_channels(message.guild.id)):
            return
        await self.db.record_messages(message.guild.id, [new_message])

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild) -> None:
        await self.db.delete_server(guild.id)
        log.info("Removed from server %d, deleted its data", guild.id)


async def setup(bot: RecapBot) -> None:
    await bot.add_cog(Tracking(bot))
