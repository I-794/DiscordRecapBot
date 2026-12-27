"""The bot itself: connects to Discord and loads the command groups in cogs/."""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from .db import Database

log = logging.getLogger(__name__)

COGS = ("tracking", "privacy", "recap", "leaderboard", "server_recap", "settings", "importer")


async def manage_server_only(cog: commands.Cog, interaction: discord.Interaction) -> bool:
    """Set a cog's interaction_check to this to limit it to people who can manage the server."""
    if not interaction.permissions.manage_guild:
        raise app_commands.MissingPermissions(["manage_guild"])
    return True


class RecapBot(commands.Bot):
    def __init__(self, db: Database):
        super().__init__(
            command_prefix=commands.when_mentioned,
            help_command=None,
            # message_content is the only one that has to be switched on in the Developer Portal.
            intents=discord.Intents(guilds=True, guild_messages=True, message_content=True),
            allowed_mentions=discord.AllowedMentions.none(),
            max_messages=None,  # don't keep message text in memory
        )
        self.db = db
        self.tree.error(self.on_command_failed)

    async def load_cogs(self) -> None:
        for name in COGS:
            await self.load_extension(f"recapbot.cogs.{name}")

    async def setup_hook(self) -> None:
        await self.load_cogs()
        await self.tree.sync()

    async def on_ready(self) -> None:
        log.info("Logged in as %s, in %d servers", self.user, len(self.guilds))

    async def on_message(self, message: discord.Message) -> None:
        """This bot only has slash commands, so skip the library's text command handling."""

    async def on_command_failed(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        if isinstance(error, app_commands.MissingPermissions):
            text = "You need the Manage Server permission to use that command."
        else:
            log.error("Command failed", exc_info=error)
            text = "Something went wrong on my end. Try again in a minute."
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)
