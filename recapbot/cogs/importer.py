"""/import: count messages from before the bot joined."""

import asyncio
import logging

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from ..bot import RecapBot, manage_server_only
from ..db import ImportProgress
from ..history import ReadableChannel, count_history, is_ignored, readable_channels
from ..text import plural

log = logging.getLogger(__name__)

RETRY_SECONDS = 60
MAX_RETRIES = 10  # in a row, without getting through a single batch


@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
class Importer(commands.GroupCog, group_name="import", group_description="Count messages from before I joined"):
    interaction_check = manage_server_only

    def __init__(self, bot: RecapBot):
        self.bot = bot
        self.db = bot.db
        self.running: dict[int, asyncio.Task] = {}

    async def cog_unload(self) -> None:
        # The saved state stays "running", so these pick up again next time the bot starts.
        for guild_id in list(self.running):
            await self.cancel(guild_id)

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        for guild in self.bot.guilds:
            if guild.id not in self.running and (await self.db.settings(guild.id)).import_state == "running":
                self.launch(guild)

    def launch(self, guild: discord.Guild) -> None:
        self.running[guild.id] = asyncio.create_task(self.run(guild))

    async def cancel(self, guild_id: int) -> None:
        task = self.running.pop(guild_id, None)
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def run(self, guild: discord.Guild) -> None:
        state = "failed"
        try:
            for channel in readable_channels(guild, set()):
                # Look this up each time, in case an admin ignores a channel during a long import.
                if not is_ignored(channel, await self.db.ignored_channels(guild.id)):
                    await self.import_channel(guild, channel)
            state = "done"
        except asyncio.CancelledError:
            raise  # whoever cancelled it decides what the state should be
        except Exception:
            log.exception("Import failed in server %d", guild.id)
        await self.db.update_settings(guild.id, import_state=state)
        self.running.pop(guild.id, None)
        log.info("Import in server %d finished: %s", guild.id, state)

    async def import_channel(self, guild: discord.Guild, channel: ReadableChannel) -> None:
        progress = (await self.db.import_progress(guild.id)).get(channel.id, ImportProgress())
        retries = 0
        while not progress.done:
            try:
                async for last_id, amount in count_history(self.bot, guild, channel, before=progress.before_id):
                    progress = ImportProgress(last_id, progress.scanned + amount)
                    await self.db.save_import_progress(guild.id, channel.id, progress)
                    retries = 0
            except (discord.Forbidden, discord.NotFound):
                pass  # lost access to the channel, or it was deleted, so move on
            except (discord.HTTPException, aiohttp.ClientError, OSError):
                retries += 1
                if retries > MAX_RETRIES:
                    raise
                log.warning("Import hit a connection problem in server %d, retrying", guild.id)
                await asyncio.sleep(RETRY_SECONDS)
                continue
            progress = ImportProgress(progress.before_id, progress.scanned, done=True)
            await self.db.save_import_progress(guild.id, channel.id, progress)

    @app_commands.command(description="Start counting old messages, or pick up where it left off")
    async def start(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild.id in self.running:
            await interaction.response.send_message(
                "An import is already running. Check on it with `/import status`.", ephemeral=True
            )
            return
        settings = await self.db.settings(guild.id)
        if settings.import_state == "done":
            # Starting over is safe because messages are never counted twice.
            await self.db.clear_import_progress(guild.id)
        await self.db.update_settings(guild.id, import_state="running")
        self.launch(guild)
        await interaction.response.send_message(
            "Import started. Discord limits how fast I can read, so a big server can take hours. "
            "You can keep chatting, and `/import status` shows how it's going.\n"
            f"Times are being saved in the `{settings.timezone}` timezone. If that's wrong, "
            "use `/import stop`, then `/config timezone`, then start again.",
            ephemeral=True,
        )

    @app_commands.command(description="See how the import is going")
    async def status(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        state = (await self.db.settings(guild.id)).import_state
        if state == "never":
            await interaction.response.send_message(
                "Nothing has been imported yet. Start with `/import start`.", ephemeral=True
            )
            return
        progress = await self.db.import_progress(guild.id)
        channels = readable_channels(guild, await self.db.ignored_channels(guild.id))
        done = sum(1 for channel in channels if channel.id in progress and progress[channel.id].done)
        scanned = sum(channel.scanned for channel in progress.values())
        summary = {
            "running": "The import is running.",
            "stopped": "The import is paused. Use `/import start` to continue.",
            "failed": "The import ran into a problem and stopped. Use `/import start` to continue.",
            "done": "The import is finished.",
        }[state]
        await interaction.response.send_message(
            f"{summary}\nRead {plural(scanned, 'message')} so far. "
            f"Finished {done:,} of {plural(len(channels), 'channel')}.",
            ephemeral=True,
        )

    @app_commands.command(description="Pause the import")
    async def stop(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id not in self.running:
            await interaction.response.send_message("No import is running.", ephemeral=True)
            return
        await self.cancel(interaction.guild_id)
        await self.db.update_settings(interaction.guild_id, import_state="stopped")
        await interaction.response.send_message(
            "Import paused. Use `/import start` to pick up where it left off.", ephemeral=True
        )


async def setup(bot: RecapBot) -> None:
    await bot.add_cog(Importer(bot))
