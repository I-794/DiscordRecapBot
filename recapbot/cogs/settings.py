"""/config: server settings for admins."""

from typing import Literal
from zoneinfo import available_timezones

import discord
from discord import app_commands
from discord.ext import commands

from ..bot import RecapBot, manage_server_only
from ..counting import split_words
from ..periods import last_finished, local_now

TIMEZONES = sorted(available_timezones())

Channel = discord.TextChannel | discord.VoiceChannel | discord.StageChannel | discord.ForumChannel | discord.CategoryChannel


@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
class Settings(commands.GroupCog, group_name="config", group_description="Change how I work in this server"):
    interaction_check = manage_server_only

    def __init__(self, bot: RecapBot):
        self.db = bot.db

    @app_commands.command(description="See the current settings")
    async def show(self, interaction: discord.Interaction) -> None:
        guild_id = interaction.guild_id
        settings = await self.db.settings(guild_id)
        ignored = ", ".join(f"<#{channel_id}>" for channel_id in sorted(await self.db.ignored_channels(guild_id)))
        hidden = ", ".join(f"||{word}||" for word in sorted(await self.db.hidden_words(guild_id)))
        embed = discord.Embed(title="Settings", color=0x338CED)
        recaps = "Off"
        if settings.recap_schedule != "off":
            recaps = f"{settings.recap_schedule.capitalize()} in <#{settings.recap_channel_id}>"
        embed.add_field(name="Automatic recaps", value=recaps, inline=False)
        embed.add_field(name="Timezone", value=settings.timezone, inline=False)
        embed.add_field(name="Ignored channels", value=shorten(ignored) or "None", inline=False)
        embed.add_field(name="Hidden words", value=shorten(hidden) or "Just the built-in list", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(description="Post a server recap automatically every week or month")
    @app_commands.describe(schedule="How often to post", channel="Where to post (this channel, if left empty)")
    async def recaps(
        self,
        interaction: discord.Interaction,
        schedule: Literal["weekly", "monthly", "off"],
        channel: discord.TextChannel | None = None,
    ) -> None:
        guild_id = interaction.guild_id
        if schedule == "off":
            await self.db.update_settings(guild_id, recap_schedule="off")
            await interaction.response.send_message("Automatic recaps are off.", ephemeral=True)
            return
        channel = channel or interaction.channel
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message("Pick a normal text channel for recaps.", ephemeral=True)
            return
        permissions = channel.permissions_for(interaction.guild.me)
        if not (permissions.view_channel and permissions.send_messages and permissions.attach_files):
            await interaction.response.send_message(
                f"I can't post there. Give me View Channel, Send Messages, and Attach Files in {channel.mention} first.",
                ephemeral=True,
            )
            return
        settings = await self.db.settings(guild_id)
        await self.db.update_settings(
            guild_id,
            recap_schedule=schedule,
            recap_channel_id=channel.id,
            # Count the last finished one as already posted, so the first post is the next one.
            last_recap=last_finished(schedule, local_now(settings.timezone)).label,
        )
        when = "Monday" if schedule == "weekly" else "month on the 1st"
        await interaction.response.send_message(
            f"I'll post a server recap in {channel.mention} every {when}, around 9 AM ({settings.timezone} time).",
            ephemeral=True,
        )

    @app_commands.command(description="Set the timezone used for busiest hours, streaks, and recaps")
    @app_commands.describe(name="Start typing a city, like New York")
    async def timezone(self, interaction: discord.Interaction, name: str) -> None:
        if name not in TIMEZONES:
            await interaction.response.send_message(
                "I don't know that timezone. Pick one from the list that pops up as you type.", ephemeral=True
            )
            return
        await self.db.update_settings(interaction.guild_id, timezone=name)
        await interaction.response.send_message(
            f"Timezone set to `{name}`. Messages I've already counted keep their old times.", ephemeral=True
        )

    @timezone.autocomplete("name")
    async def suggest_timezones(self, interaction: discord.Interaction, typed: str) -> list[app_commands.Choice[str]]:
        typed = typed.lower().replace(" ", "_")
        matches = [name for name in TIMEZONES if typed in name.lower()]
        return [app_commands.Choice(name=name, value=name) for name in matches[:25]]

    @app_commands.command(description="Stop counting messages in a channel or a whole category")
    async def ignore(self, interaction: discord.Interaction, channel: Channel) -> None:
        await self.db.set_channel_ignored(interaction.guild_id, channel.id, True)
        await interaction.response.send_message(
            f"I'll ignore {channel.mention} from now on. Messages I've already counted there stay counted.",
            ephemeral=True,
        )

    @app_commands.command(description="Start counting messages in a channel again")
    async def unignore(self, interaction: discord.Interaction, channel: Channel) -> None:
        await self.db.set_channel_ignored(interaction.guild_id, channel.id, False)
        await interaction.response.send_message(
            f"I'm counting {channel.mention} again. To add what I missed, use `/import start`.", ephemeral=True
        )

    @app_commands.command(description="Keep a word off cards, lists, and leaderboards")
    async def hideword(self, interaction: discord.Interaction, word: app_commands.Range[str, 1, 50]) -> None:
        await self.change_hidden_word(interaction, word, hidden=True)

    @app_commands.command(description="Allow a word you hid earlier")
    async def unhideword(self, interaction: discord.Interaction, word: app_commands.Range[str, 1, 50]) -> None:
        await self.change_hidden_word(interaction, word, hidden=False)

    async def change_hidden_word(self, interaction: discord.Interaction, word: str, hidden: bool) -> None:
        words = split_words(word)  # clean it up the same way messages are
        if len(words) != 1:
            await interaction.response.send_message("Give me exactly one word.", ephemeral=True)
            return
        await self.db.set_word_hidden(interaction.guild_id, words[0], hidden)
        change = "won't show up anymore" if hidden else "can show up again, unless it's on the built-in list"
        await interaction.response.send_message(f"||{words[0]}|| {change}.", ephemeral=True)


def shorten(text: str, limit: int = 1000) -> str:
    """Embed fields can hold 1024 characters. Cut at a comma so nothing is chopped in half."""
    return text if len(text) <= limit else text[:limit].rsplit(", ", 1)[0] + ", and more"


async def setup(bot: RecapBot) -> None:
    await bot.add_cog(Settings(bot))
