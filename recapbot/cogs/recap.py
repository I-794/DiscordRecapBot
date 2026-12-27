"""/recap and /topwords: stats for one person."""

import asyncio
import io

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from ..bot import RecapBot
from ..cards import draw_recap, drawable_name
from ..periods import PeriodName, local_now, recent
from ..stats import build_recap, top_words


async def fetch_picture(asset: discord.Asset | None) -> bytes | None:
    """Download an avatar or server icon. A card without a picture is better than no card."""
    if asset is None:
        return None
    try:
        return await asset.replace(size=256, format="png").read()
    except (discord.HTTPException, aiohttp.ClientError, TimeoutError):
        return None


class Recap(commands.Cog):
    def __init__(self, bot: RecapBot):
        self.db = bot.db

    async def unavailable_reason(self, interaction: discord.Interaction, member: discord.Member) -> str | None:
        """Why this person can't have a recap, or None if they can."""
        if member.bot:
            return "Bots don't get recaps."
        if member.id in await self.db.opted_out_users(interaction.guild_id):
            if member == interaction.user:
                return "You're opted out. Use `/privacy optin` if you want recaps again."
            return f"{member.mention} has opted out of recaps."
        return None

    @app_commands.command(description="Get a card with your top words and stats")
    @app_commands.describe(member="Whose recap to show (you, if left empty)", period="How far back to look")
    @app_commands.guild_only()
    async def recap(
        self, interaction: discord.Interaction, member: discord.Member | None = None, period: PeriodName = "month"
    ) -> None:
        member = member or interaction.user
        if reason := await self.unavailable_reason(interaction, member):
            await interaction.response.send_message(reason, ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        settings = await self.db.settings(interaction.guild_id)
        span = recent(period, local_now(settings.timezone).date())
        recap = await build_recap(self.db, interaction.guild_id, member.id, span)
        if recap is None:
            await interaction.followup.send(f"I haven't counted any messages from {member.mention} in that time.")
            return
        picture = await fetch_picture(member.display_avatar)
        # Drawing is slow enough to hold up the bot, so do it in another thread.
        png = await asyncio.to_thread(draw_recap, recap, drawable_name(member.display_name, member.name), picture)
        await interaction.followup.send(file=discord.File(io.BytesIO(png), "recap.png"))

    @app_commands.command(description="See a longer list of your most used words")
    @app_commands.describe(member="Whose words to show (you, if left empty)", period="How far back to look")
    @app_commands.guild_only()
    async def topwords(
        self, interaction: discord.Interaction, member: discord.Member | None = None, period: PeriodName = "month"
    ) -> None:
        member = member or interaction.user
        if reason := await self.unavailable_reason(interaction, member):
            await interaction.response.send_message(reason, ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        settings = await self.db.settings(interaction.guild_id)
        span = recent(period, local_now(settings.timezone).date())
        words = await top_words(self.db, interaction.guild_id, member.id, span, limit=20)
        if not words:
            await interaction.followup.send(f"I haven't counted any standout words from {member.mention} in that time.")
            return
        lines = [f"{i}. **{discord.utils.escape_markdown(word)}** {count:,}" for i, (word, count) in enumerate(words, 1)]
        embed = discord.Embed(title="Top words", description="\n".join(lines), color=0x338CED)
        embed.set_author(name=member.display_name, icon_url=member.display_avatar.url)
        embed.set_footer(text=span.label)
        await interaction.followup.send(embed=embed)


async def setup(bot: RecapBot) -> None:
    await bot.add_cog(Recap(bot))
