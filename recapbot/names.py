"""Looks up the people in a ranking and picks what to call them."""

import asyncio

import discord

from .cards import drawable_name

FORMER_MEMBER = "Former member"


async def find_member(guild: discord.Guild, user_id: int) -> discord.Member | None:
    """The member, or None if they left the server."""
    member = guild.get_member(user_id)
    if member is None:
        try:
            member = await guild.fetch_member(user_id)
        except discord.HTTPException:
            return None
    return member


async def find_names(guild: discord.Guild, user_ids: list[int], *, for_card: bool = False) -> list[str]:
    """Everyone's display name. Names for cards only use letters the card fonts have."""
    members = await asyncio.gather(*(find_member(guild, user_id) for user_id in user_ids))
    names = []
    for member in members:
        if member is None:
            names.append(FORMER_MEMBER)
        elif for_card:
            names.append(drawable_name(member.display_name, member.name))
        else:
            names.append(member.display_name)
    return names
