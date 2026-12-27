"""/serverrecap, plus the weekly or monthly recap that posts itself."""

import asyncio
import io
import logging

import discord
from discord import app_commands
from discord.ext import commands, tasks

from ..bot import RecapBot
from ..cards import draw_server_recap, drawable_name
from ..names import find_names
from ..periods import Period, PeriodName, last_finished, local_now, recent
from ..stats import build_server_recap
from .recap import fetch_picture

log = logging.getLogger(__name__)


class ServerRecap(commands.Cog):
    def __init__(self, bot: RecapBot):
        self.bot = bot
        self.db = bot.db

    async def cog_load(self) -> None:
        self.post_scheduled.start()

    async def cog_unload(self) -> None:
        self.post_scheduled.cancel()

    async def make_card(self, guild: discord.Guild, period: Period) -> discord.File | None:
        """The server's card, or None if nobody chatted."""
        recap = await build_server_recap(self.db, guild.id, period)
        if recap is None:
            return None
        names = await find_names(guild, [user_id for user_id, _ in recap.top_people], for_card=True)
        people = [(name, messages) for name, (_, messages) in zip(names, recap.top_people, strict=True)]
        picture = await fetch_picture(guild.icon)
        png = await asyncio.to_thread(draw_server_recap, recap, drawable_name(guild.name, "This server"), people, picture)
        return discord.File(io.BytesIO(png), "server_recap.png")

    @app_commands.command(description="Get a card with the whole server's top words and stats")
    @app_commands.describe(period="How far back to look")
    @app_commands.guild_only()
    async def serverrecap(self, interaction: discord.Interaction, period: PeriodName = "month") -> None:
        await interaction.response.defer(thinking=True)
        settings = await self.db.settings(interaction.guild_id)
        card = await self.make_card(interaction.guild, recent(period, local_now(settings.timezone).date()))
        if card is None:
            await interaction.followup.send("I haven't counted any messages here in that time.")
        else:
            await interaction.followup.send(file=card)

    @tasks.loop(minutes=10)
    async def post_scheduled(self) -> None:
        tracking = self.bot.get_cog("Tracking")
        for guild in list(self.bot.guilds):
            # Wait until missed messages are counted, or the recap would be missing them.
            if guild.id not in tracking.caught_up:
                continue
            try:
                await self.post_if_due(guild)
            except Exception:
                log.exception("Couldn't post the recap in server %d, trying again in 10 minutes", guild.id)

    @post_scheduled.before_loop
    async def wait_for_connection(self) -> None:
        await self.bot.wait_until_ready()

    async def post_if_due(self, guild: discord.Guild) -> None:
        settings = await self.db.settings(guild.id)
        if settings.recap_schedule == "off":
            return
        channel = guild.get_channel(settings.recap_channel_id)
        if channel is None:
            return  # it was deleted, so there's nowhere to post until an admin picks a new one
        period = last_finished(settings.recap_schedule, local_now(settings.timezone))
        # Mark it as posted first. If the bot stops halfway, skipping one beats posting it twice.
        if not await self.db.claim_recap(guild.id, period.label):
            return
        try:
            card = await self.make_card(guild, period)
            if card is not None:
                await channel.send(f"The {settings.recap_schedule} recap is here.", file=card)
        except Exception:
            await self.db.update_settings(guild.id, last_recap=settings.last_recap)
            raise


async def setup(bot: RecapBot) -> None:
    await bot.add_cog(ServerRecap(bot))
