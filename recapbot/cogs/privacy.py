"""/privacy: see what's stored about you, stop tracking, or delete it."""

from datetime import date

import discord
from discord import app_commands
from discord.ext import commands

from ..bot import RecapBot
from ..db import Database
from ..text import plural

INFO = """**What I store about you in this server**
- How many messages, words, questions, all-caps messages, and emojis you send, by day and hour
- How many times you use each word, by day

**What I don't store**
- The text of your messages. I count the words, then throw the text away.

I also keep the IDs of messages I've counted so I don't count them twice. Those aren't linked to you.

**Your options**
- `/privacy optout`: stop counting my messages and hide my stats
- `/privacy optin`: start counting again
- `/privacy delete`: erase my stats and opt out"""


class ConfirmDelete(discord.ui.View):
    def __init__(self, db: Database):
        super().__init__(timeout=120)
        self.db = db

    @discord.ui.button(label="Delete my stats", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.db.opt_out(interaction.guild_id, interaction.user.id, delete=True)
        self.stop()
        await interaction.response.edit_message(
            content="Done. Your stats in this server are gone, and I've stopped counting your messages.", view=None
        )

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.stop()
        await interaction.response.edit_message(content="Okay, nothing was deleted.", view=None)


@app_commands.guild_only()
class Privacy(commands.GroupCog, group_name="privacy", group_description="See or delete what I store about you"):
    def __init__(self, bot: RecapBot):
        self.db = bot.db

    @app_commands.command(description="See what I store about you")
    async def info(self, interaction: discord.Interaction) -> None:
        totals = await self.db.totals(interaction.guild_id, interaction.user.id, None, date.max)
        opted_out = interaction.user.id in await self.db.opted_out_users(interaction.guild_id)
        status = "You're opted out, so I'm not counting your messages." if opted_out else "I'm counting your messages."
        stored = f"So far I've counted {plural(totals.messages, 'message')} and {plural(totals.words, 'word')} from you. {status}"
        await interaction.response.send_message(f"{INFO}\n\n{stored}", ephemeral=True)

    @app_commands.command(description="Stop counting my messages and hide my stats")
    async def optout(self, interaction: discord.Interaction) -> None:
        await self.db.opt_out(interaction.guild_id, interaction.user.id)
        await interaction.response.send_message(
            "You're opted out. I've stopped counting your messages, and your recap and leaderboard spots are hidden. "
            "Your old counts are still saved in case you come back. To erase them, use `/privacy delete`.",
            ephemeral=True,
        )

    @app_commands.command(description="Start counting my messages again")
    async def optin(self, interaction: discord.Interaction) -> None:
        await self.db.opt_in(interaction.guild_id, interaction.user.id)
        await interaction.response.send_message("You're in. I'm counting your messages from now on.", ephemeral=True)

    @app_commands.command(description="Erase my stats in this server and opt out")
    async def delete(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            "This erases all your stats in this server and stops me from counting your messages. "
            "I can't bring the old stats back, even if you opt in again later.",
            view=ConfirmDelete(self.db),
            ephemeral=True,
        )


async def setup(bot: RecapBot) -> None:
    await bot.add_cog(Privacy(bot))
