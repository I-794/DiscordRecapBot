"""/leaderboard: who's on top."""

from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from ..bot import RecapBot
from ..counting import is_hidden, split_words
from ..names import find_names
from ..periods import Period, PeriodName, local_now, recent
from ..stats import longest_streak
from ..text import plural

SIZE = 10


@app_commands.guild_only()
class Leaderboard(commands.GroupCog, group_name="leaderboard", group_description="See who's on top"):
    def __init__(self, bot: RecapBot):
        self.db = bot.db

    async def period(self, guild_id: int, name: PeriodName) -> Period:
        settings = await self.db.settings(guild_id)
        return recent(name, local_now(settings.timezone).date())

    async def send(
        self, interaction: discord.Interaction, title: str, ranking: list[tuple[int, int]], unit: str, period: Period
    ) -> None:
        if not ranking:
            await interaction.followup.send("Nobody's on this leaderboard yet.")
            return
        names = await find_names(interaction.guild, [user_id for user_id, _ in ranking])
        lines = [
            f"{place}. **{discord.utils.escape_markdown(name)}** {plural(amount, unit)}"
            for place, (name, (_, amount)) in enumerate(zip(names, ranking, strict=True), 1)
        ]
        embed = discord.Embed(title=title, description="\n".join(lines), color=0x338CED)
        embed.set_footer(text=period.label)
        await interaction.followup.send(embed=embed)

    @app_commands.command(description="Rank people by messages, words, or longest streak")
    @app_commands.describe(rank_by="What to rank people by", period="How far back to look")
    async def stats(
        self,
        interaction: discord.Interaction,
        rank_by: Literal["messages", "words", "streak"] = "messages",
        period: PeriodName = "month",
    ) -> None:
        await interaction.response.defer(thinking=True)
        span = await self.period(interaction.guild_id, period)
        if rank_by == "streak":
            days = await self.db.active_days(interaction.guild_id, span.start, span.end)
            streaks = [(user_id, longest_streak(user_days)) for user_id, user_days in days.items()]
            ranking = sorted(streaks, key=lambda item: (-item[1], item[0]))[:SIZE]
            await self.send(interaction, "Longest streaks", ranking, "day", span)
        else:
            ranking = await self.db.top_users(interaction.guild_id, rank_by, span.start, span.end, SIZE)
            await self.send(interaction, f"Most {rank_by}", ranking, rank_by.removesuffix("s"), span)

    @app_commands.command(description="See who says a word the most")
    @app_commands.describe(word="One word, like bro", period="How far back to look")
    async def word(
        self, interaction: discord.Interaction, word: app_commands.Range[str, 1, 50], period: PeriodName = "month"
    ) -> None:
        words = split_words(word)  # clean it up the same way messages are
        if len(words) != 1:
            await interaction.response.send_message("Give me exactly one word, like `bro`.", ephemeral=True)
            return
        if is_hidden(words[0], await self.db.hidden_words(interaction.guild_id)):
            await interaction.response.send_message("That word is hidden here, so I can't rank it.", ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        span = await self.period(interaction.guild_id, period)
        ranking = await self.db.top_users_for_word(interaction.guild_id, words[0], span.start, span.end, SIZE)
        await self.send(interaction, f'Who says "{words[0]}" the most', ranking, "time", span)


async def setup(bot: RecapBot) -> None:
    await bot.add_cog(Leaderboard(bot))
