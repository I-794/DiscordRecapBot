"""Stand-ins for the parts of Discord that commands use."""

from types import SimpleNamespace

import discord


class FakeMember(SimpleNamespace):
    def __init__(self, id, name="user", bot=False):
        super().__init__(id=id, name=name, display_name=name, mention=f"<@{id}>", bot=bot)
        self.display_avatar = FakeAvatar()

    def __eq__(self, other):
        return self.id == other.id


class FakeAvatar:
    url = "https://cdn.discordapp.com/embed/avatars/0.png"

    def replace(self, **_):
        return self

    async def read(self):
        raise discord.HTTPException(SimpleNamespace(status=500, reason="no pictures in tests"), "")


class FakeInteraction:
    """Remembers what a command replied with, in self.replies."""

    def __init__(self, guild_id, user, guild=None):
        self.guild_id, self.user, self.guild = guild_id, user, guild
        self.replies = []
        self.response = SimpleNamespace(send_message=self._reply, defer=self._defer, edit_message=self._reply)
        self.followup = SimpleNamespace(send=self._reply)

    async def _defer(self, **_):
        pass

    async def _reply(self, content=None, **extras):
        self.replies.append(SimpleNamespace(content=content, **extras))

    @property
    def reply(self):
        assert len(self.replies) == 1
        return self.replies[0]


class FakeChannel:
    def __init__(self, id, messages=(), category_id=None, readable=True):
        self.id, self.category_id, self.readable = id, category_id, readable
        self.mention = f"<#{id}>"
        self.messages = sorted(messages, key=lambda message: message.id)
        self.error_after = None  # raise self.error after giving out this many messages
        self.error = None
        self.given_out = 0

    @property
    def last_message_id(self):
        return self.messages[-1].id if self.messages else None

    def permissions_for(self, _):
        return SimpleNamespace(view_channel=self.readable, read_message_history=self.readable)

    async def history(self, limit, before, after, oldest_first):
        assert limit is None
        found = [
            m for m in self.messages if (before is None or m.id < before.id) and (after is None or m.id > after.id)
        ]
        for message in found if oldest_first else reversed(found):
            if self.error_after is not None and self.given_out >= self.error_after:
                self.error_after = None
                raise self.error
            self.given_out += 1
            yield message


class FakeGuild(SimpleNamespace):
    def __init__(self, id, channels):
        super().__init__(
            id=id, text_channels=channels, voice_channels=[], stage_channels=[], threads=[], me=None, unavailable=False
        )


class FakeBot:
    def __init__(self, db, guild):
        self.db, self.guilds, self.cogs = db, [guild], {}

    def get_guild(self, guild_id):
        return next((guild for guild in self.guilds if guild.id == guild_id), None)

    def get_cog(self, name):
        return self.cogs.get(name)


def http_error(kind, status):
    return kind(SimpleNamespace(status=status, reason="test"), "")


def discord_message(id=None, text="hello world", user=10, created_at=None, bot=False):
    created_at = created_at or discord.utils.utcnow()
    return SimpleNamespace(
        id=id or discord.utils.time_snowflake(created_at),
        author=SimpleNamespace(id=user, bot=bot),
        webhook_id=None,
        type=discord.MessageType.default,
        created_at=created_at,
        content=text,
    )
