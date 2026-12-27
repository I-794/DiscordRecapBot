"""Shared helpers for reading Discord messages, used by live tracking, catch-up, and import."""

import discord

from .counting import count_message
from .db import NewMessage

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
