"""Counts messages as they come in, and catches up on any sent while the bot was offline."""

import logging
from datetime import timedelta

import discord
from discord.ext import commands, tasks

from ..bot import RecapBot
from ..history import count_history, is_ignored, readable_channels, to_new_message

log = logging.getLogger(__name__)

# A dropped connection can take a minute or two to notice. Staying this far behind means those
# messages get checked again. Checking twice is fine, since nothing is counted twice.
SAFETY_MARGIN = timedelta(minutes=5)


class Tracking(commands.Cog):
    """Each server has a "caught up to" marker: every message before it has been counted.

    While connected, the marker follows the clock. After a disconnect it stays put until the missed
    messages have been counted, so a crash partway through can't leave a gap.
    """

    def __init__(self, bot: RecapBot):
        self.bot = bot
        self.db = bot.db
        self.caught_up: set[int] = set()  # servers with nothing missed since the last disconnect
        self.connected = False
        self.disconnects = 0

    async def cog_load(self) -> None:
        self.keep_caught_up.start()

    async def cog_unload(self) -> None:
        self.keep_caught_up.cancel()

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None:
            return
        new_message = to_new_message(message)
        if new_message is None or is_ignored(message.channel, await self.db.ignored_channels(message.guild.id)):
            return
        await self.db.record_messages(message.guild.id, [new_message])

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        self.connected = True

    @commands.Cog.listener()
    async def on_resumed(self) -> None:
        self.connected = True

    @commands.Cog.listener()
    async def on_disconnect(self) -> None:
        self.connected = False
        self.disconnects += 1
        self.caught_up.clear()

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild) -> None:
        self.caught_up.discard(guild.id)
        importer = self.bot.get_cog("Importer")
        if importer is not None:
            await importer.cancel(guild.id)
        await self.db.delete_server(guild.id)
        log.info("Removed from server %d, deleted its data", guild.id)

    @tasks.loop(minutes=1)
    async def keep_caught_up(self) -> None:
        for guild in list(self.bot.guilds):
            # While disconnected we can't tell which channels have new messages, so wait.
            if guild.unavailable or not self.connected:
                continue
            try:
                await self.update_marker(guild)
            except Exception:
                log.exception("Couldn't catch up in server %d, trying again in a minute", guild.id)

    @keep_caught_up.before_loop
    async def wait_for_connection(self) -> None:
        await self.bot.wait_until_ready()

    async def update_marker(self, guild: discord.Guild) -> None:
        disconnects = self.disconnects
        new_marker = discord.utils.time_snowflake(discord.utils.utcnow() - SAFETY_MARGIN)
        marker = (await self.db.settings(guild.id)).caught_up_to
        # No marker means the bot just joined. Older messages are up to /import.
        if marker is not None and guild.id not in self.caught_up:
            await self.count_missed(guild, marker)
        if disconnects != self.disconnects or self.bot.get_guild(guild.id) is None:
            return  # disconnected or removed in the meantime
        self.caught_up.add(guild.id)
        await self.db.update_settings(guild.id, caught_up_to=max(new_marker, marker or 0))

    async def count_missed(self, guild: discord.Guild, marker: int) -> None:
        total = 0
        for channel in readable_channels(guild, await self.db.ignored_channels(guild.id)):
            if channel.last_message_id is None or channel.last_message_id <= marker:
                continue
            try:
                async for _, amount in count_history(self.bot, guild, channel, after=marker):
                    total += amount
            except (discord.Forbidden, discord.NotFound):
                continue  # lost access to the channel, or it was deleted
        if total:
            log.info("Caught up in server %d, checked %d messages", guild.id, total)


async def setup(bot: RecapBot) -> None:
    await bot.add_cog(Tracking(bot))
