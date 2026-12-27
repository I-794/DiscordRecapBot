"""Looks up display names for people in a ranking."""

import asyncio

import discord


async def member_name(guild: discord.Guild, user_id: int) -> str:
    member = guild.get_member(user_id)
    if member is None:
        try:
            member = await guild.fetch_member(user_id)
        except discord.NotFound:
            return "Former member"
        except discord.HTTPException:
            return "Unknown member"
    return member.display_name


async def member_names(guild: discord.Guild, user_ids: list[int]) -> list[str]:
    return list(await asyncio.gather(*(member_name(guild, user_id) for user_id in user_ids)))
