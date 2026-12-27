"""Shared helpers for reading Discord messages, used by live tracking, catch-up, and import."""

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import discord

from .counting import count_message
from .db import NewMessage

if TYPE_CHECKING:
    from .bot import RecapBot

COUNTED_TYPES = (discord.MessageType.default, discord.MessageType.reply)
BATCH_SIZE = 100

ReadableChannel = discord.TextChannel | discord.VoiceChannel | discord.StageChannel | discord.Thread


def to_new_message(message: discord.Message) -> NewMessage | None:
    """Count a message, or return None if it's from a bot or is a system message."""
    if message.author.bot or message.webhook_id is not None or message.type not in COUNTED_TYPES:
        return None
    return NewMessage(message.id, message.author.id, message.created_at, count_message(message.content))


def is_ignored(channel: discord.abc.GuildChannel | discord.Thread, ignored: set[int]) -> bool:
    """True if this channel, its parent channel (for threads), or its category is ignored."""
    if not ignored:
        return False
    ids = {channel.id}
    if isinstance(channel, discord.Thread):
        ids.add(channel.parent_id)
        parent = channel.parent
    else:
        parent = channel
    if parent is not None:
        ids.add(parent.category_id)
    return not ids.isdisjoint(ignored)


def readable_channels(guild: discord.Guild, ignored: set[int]) -> list[ReadableChannel]:
    """Every channel and active thread whose history the bot is allowed to read."""
    channels = [*guild.text_channels, *guild.voice_channels, *guild.stage_channels, *guild.threads]
    readable = []
    for channel in channels:
        if is_ignored(channel, ignored):
            continue
        if isinstance(channel, discord.Thread) and channel.parent is None:
            continue  # the bot can't see the parent channel, so it can't check permissions
        permissions = channel.permissions_for(guild.me)
        if permissions.view_channel and permissions.read_message_history:
            readable.append(channel)
    return readable


async def count_history(
    bot: "RecapBot", guild: discord.Guild, channel: ReadableChannel, *, before: int | None = None, after: int | None = None
) -> AsyncIterator[tuple[int, int]]:
    """Count a channel's old messages in batches.

    Goes from newest to oldest, or oldest to newest if "after" is given. After saving each batch, yields
    (ID of the last message in it, how many messages were in it), so the caller can save its place.
    """

    async def save(batch: list[discord.Message]) -> tuple[int, int]:
        # If the bot was just removed, its data was deleted. Don't put any back.
        if bot.get_guild(guild.id) is not None:
            await bot.db.record_messages(guild.id, [new for m in batch if (new := to_new_message(m)) is not None])
        return batch[-1].id, len(batch)

    batch: list[discord.Message] = []
    async for message in channel.history(
        limit=None,
        before=discord.Object(before) if before else None,
        after=discord.Object(after) if after else None,
        oldest_first=after is not None,
    ):
        batch.append(message)
        if len(batch) == BATCH_SIZE:
            yield await save(batch)
            batch = []
    if batch:
        yield await save(batch)
