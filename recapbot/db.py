"""Everything that touches SQLite. Only counts are stored, never message text."""

import asyncio
import sqlite3
from collections import Counter, defaultdict
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

import aiosqlite

from .counting import MessageCounts

SCHEMA = """
CREATE TABLE IF NOT EXISTS activity (
    guild_id INTEGER, user_id INTEGER, day TEXT, hour INTEGER,
    messages INTEGER NOT NULL, words INTEGER NOT NULL, questions INTEGER NOT NULL,
    all_caps INTEGER NOT NULL, emojis INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id, day, hour)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS word_counts (
    guild_id INTEGER, user_id INTEGER, day TEXT, word TEXT, count INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id, day, word)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS word_counts_by_word ON word_counts (guild_id, word, day, user_id, count);

-- IDs of messages already counted, so nothing is counted twice. Not linked to a user.
CREATE TABLE IF NOT EXISTS seen_messages (
    guild_id INTEGER, message_id INTEGER,
    PRIMARY KEY (guild_id, message_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id INTEGER PRIMARY KEY,
    timezone TEXT NOT NULL DEFAULT 'UTC',
    recap_schedule TEXT NOT NULL DEFAULT 'off',
    recap_channel_id INTEGER,
    last_recap TEXT,
    caught_up_to INTEGER,
    import_state TEXT NOT NULL DEFAULT 'never'
);

CREATE TABLE IF NOT EXISTS import_progress (
    guild_id INTEGER, channel_id INTEGER,
    before_id INTEGER, scanned INTEGER NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, channel_id)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS ignored_channels (
    guild_id INTEGER, channel_id INTEGER, PRIMARY KEY (guild_id, channel_id)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS hidden_words (
    guild_id INTEGER, word TEXT, PRIMARY KEY (guild_id, word)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS opt_outs (
    guild_id INTEGER, user_id INTEGER, PRIMARY KEY (guild_id, user_id)
) WITHOUT ROWID;
"""

# Opt-outs are kept when a server is removed, so the choice still counts if the bot comes back.
SERVER_TABLES = (
    "activity", "word_counts", "seen_messages", "guild_settings",
    "import_progress", "ignored_channels", "hidden_words",
)


@dataclass(frozen=True)
class NewMessage:
    message_id: int
    user_id: int
    created_at: datetime
    counts: MessageCounts


@dataclass(frozen=True)
class Totals:
    messages: int = 0
    words: int = 0
    questions: int = 0
    all_caps: int = 0
    emojis: int = 0


@dataclass(frozen=True)
class GuildSettings:
    timezone: str = "UTC"
    recap_schedule: str = "off"
    recap_channel_id: int | None = None
    last_recap: str | None = None
    caught_up_to: int | None = None
    import_state: str = "never"


@dataclass(frozen=True)
class ImportProgress:
    before_id: int | None = None
    scanned: int = 0
    done: bool = False


class Database:
    def __init__(self, conn: aiosqlite.Connection):
        self._conn = conn
        self._lock = asyncio.Lock()

    @classmethod
    async def open(cls, path: str) -> "Database":
        conn = await aiosqlite.connect(path, isolation_level=None)
        await conn.execute("PRAGMA journal_mode = WAL")
        await conn.execute("PRAGMA secure_delete = ON")
        await conn.executescript(SCHEMA)
        return cls(conn)

    async def close(self) -> None:
        await self._conn.close()

    @asynccontextmanager
    async def _write(self) -> AsyncIterator[aiosqlite.Connection]:
        """One write at a time, all or nothing. Live tracking and imports share this connection."""
        async with self._lock:
            try:
                await self._conn.execute("BEGIN IMMEDIATE")
                yield self._conn
                await self._conn.execute("COMMIT")
            except BaseException:
                with suppress(sqlite3.OperationalError):  # nothing to undo
                    await self._conn.execute("ROLLBACK")
                raise

    async def _rows(self, sql: str, args: Iterable = ()) -> list[tuple]:
        return list(await self._conn.execute_fetchall(sql, tuple(args)))

    # Counting

    async def record_messages(self, guild_id: int, messages: Iterable[NewMessage]) -> int:
        """Add messages to the counts. Skips any already counted. Returns how many were new."""
        async with self._write() as conn:
            timezone = ZoneInfo((await self.settings(guild_id)).timezone)
            opted_out = await self.opted_out_users(guild_id)
            activity: dict[tuple, list[int]] = defaultdict(lambda: [0] * 5)
            words: Counter[tuple] = Counter()
            new = 0
            for message in messages:
                cursor = await conn.execute(
                    "INSERT OR IGNORE INTO seen_messages VALUES (?, ?)", (guild_id, message.message_id)
                )
                if cursor.rowcount == 0 or message.user_id in opted_out:
                    continue
                new += 1
                local = message.created_at.astimezone(timezone)
                day, counts = local.date().isoformat(), message.counts
                row = activity[message.user_id, day, local.hour]
                for i, amount in enumerate(
                    (1, counts.total_words, counts.is_question, counts.is_all_caps, counts.emojis)
                ):
                    row[i] += amount
                for word, count in counts.words.items():
                    words[message.user_id, day, word] += count
            await conn.executemany(
                """INSERT INTO activity VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT DO UPDATE SET
                       messages = messages + excluded.messages, words = words + excluded.words,
                       questions = questions + excluded.questions,
                       all_caps = all_caps + excluded.all_caps, emojis = emojis + excluded.emojis""",
                [(guild_id, *key, *row) for key, row in activity.items()],
            )
            await conn.executemany(
                """INSERT INTO word_counts VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT DO UPDATE SET count = count + excluded.count""",
                [(guild_id, *key, count) for key, count in words.items()],
            )
            return new

    # Reading stats. user_id=None means the whole server.

    @staticmethod
    def _filter(guild_id: int, user_id: int | None, start: date | None, end: date) -> tuple[str, list]:
        sql, args = "guild_id = ? AND day <= ?", [guild_id, end.isoformat()]
        if start is not None:
            sql, args = sql + " AND day >= ?", [*args, start.isoformat()]
        if user_id is not None:
            sql, args = sql + " AND user_id = ?", [*args, user_id]
        return sql, args

    async def totals(self, guild_id: int, user_id: int | None, start: date | None, end: date) -> Totals:
        where, args = self._filter(guild_id, user_id, start, end)
        rows = await self._rows(
            f"""SELECT SUM(messages), SUM(words), SUM(questions), SUM(all_caps), SUM(emojis)
                FROM activity WHERE {where}""",
            args,
        )
        return Totals(*(value or 0 for value in rows[0]))

    async def messages_by_hour(
        self, guild_id: int, user_id: int | None, start: date | None, end: date
    ) -> dict[int, int]:
        where, args = self._filter(guild_id, user_id, start, end)
        return dict(await self._rows(f"SELECT hour, SUM(messages) FROM activity WHERE {where} GROUP BY hour", args))

    async def messages_by_day(
        self, guild_id: int, user_id: int | None, start: date | None, end: date
    ) -> dict[date, int]:
        where, args = self._filter(guild_id, user_id, start, end)
        rows = await self._rows(f"SELECT day, SUM(messages) FROM activity WHERE {where} GROUP BY day", args)
        return {date.fromisoformat(day): count for day, count in rows}

    async def words(
        self, guild_id: int, user_id: int | None, start: date | None, end: date
    ) -> list[tuple[str, int]]:
        """Every word used and how often, most used first."""
        where, args = self._filter(guild_id, user_id, start, end)
        return await self._rows(
            f"SELECT word, SUM(count) AS uses FROM word_counts WHERE {where} GROUP BY word ORDER BY uses DESC, word",
            args,
        )

    async def words_vs_server(
        self, guild_id: int, user_id: int, start: date | None, end: date, min_uses: int
    ) -> list[tuple[str, int, int]]:
        """(word, uses by this person, uses by the whole server) for words they use often."""
        mine, mine_args = self._filter(guild_id, user_id, start, end)
        everyone, everyone_args = self._filter(guild_id, None, start, end)
        return await self._rows(
            f"""SELECT mine.word, mine.uses,
                       (SELECT SUM(count) FROM word_counts WHERE word = mine.word AND {everyone})
                FROM (SELECT word, SUM(count) AS uses FROM word_counts WHERE {mine}
                      GROUP BY word HAVING uses >= ?) AS mine""",
            [*everyone_args, *mine_args, min_uses],
        )

    async def top_users(
        self, guild_id: int, column: str, start: date | None, end: date, limit: int
    ) -> list[tuple[int, int]]:
        if column not in ("messages", "words"):
            raise ValueError(f"can't rank by {column}")
        where, args = self._filter(guild_id, None, start, end)
        return await self._rows(
            f"""SELECT user_id, SUM({column}) AS total FROM activity WHERE {where}
                AND user_id NOT IN (SELECT user_id FROM opt_outs WHERE guild_id = ?)
                GROUP BY user_id HAVING total > 0 ORDER BY total DESC, user_id LIMIT ?""",
            [*args, guild_id, limit],
        )

    async def top_users_for_word(
        self, guild_id: int, word: str, start: date | None, end: date, limit: int
    ) -> list[tuple[int, int]]:
        where, args = self._filter(guild_id, None, start, end)
        return await self._rows(
            f"""SELECT user_id, SUM(count) AS total FROM word_counts WHERE {where} AND word = ?
                AND user_id NOT IN (SELECT user_id FROM opt_outs WHERE guild_id = ?)
                GROUP BY user_id ORDER BY total DESC, user_id LIMIT ?""",
            [*args, word, guild_id, limit],
        )

    async def active_days(self, guild_id: int, start: date | None, end: date) -> dict[int, list[date]]:
        """The days each person sent at least one message."""
        where, args = self._filter(guild_id, None, start, end)
        rows = await self._rows(
            f"""SELECT DISTINCT user_id, day FROM activity WHERE {where}
                AND user_id NOT IN (SELECT user_id FROM opt_outs WHERE guild_id = ?)""",
            [*args, guild_id],
        )
        days: dict[int, list[date]] = defaultdict(list)
        for user_id, day in rows:
            days[user_id].append(date.fromisoformat(day))
        return days

    async def active_user_count(self, guild_id: int, start: date | None, end: date) -> int:
        where, args = self._filter(guild_id, None, start, end)
        return (await self._rows(f"SELECT COUNT(DISTINCT user_id) FROM activity WHERE {where}", args))[0][0]

    # Privacy

    async def opted_out_users(self, guild_id: int) -> set[int]:
        return {row[0] for row in await self._rows("SELECT user_id FROM opt_outs WHERE guild_id = ?", [guild_id])}

    async def opt_out(self, guild_id: int, user_id: int, *, delete: bool = False) -> None:
        async with self._write() as conn:
            await conn.execute("INSERT OR IGNORE INTO opt_outs VALUES (?, ?)", (guild_id, user_id))
            if delete:
                for table in ("activity", "word_counts"):
                    await conn.execute(f"DELETE FROM {table} WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))

    async def opt_in(self, guild_id: int, user_id: int) -> None:
        async with self._write() as conn:
            await conn.execute("DELETE FROM opt_outs WHERE guild_id = ? AND user_id = ?", (guild_id, user_id))

    async def delete_server(self, guild_id: int) -> None:
        async with self._write() as conn:
            for table in SERVER_TABLES:
                await conn.execute(f"DELETE FROM {table} WHERE guild_id = ?", (guild_id,))

    # Server settings

    async def settings(self, guild_id: int) -> GuildSettings:
        rows = await self._rows(
            """SELECT timezone, recap_schedule, recap_channel_id, last_recap, caught_up_to, import_state
               FROM guild_settings WHERE guild_id = ?""",
            [guild_id],
        )
        return GuildSettings(*rows[0]) if rows else GuildSettings()

    async def update_settings(self, guild_id: int, **changes: str | int | None) -> None:
        unknown = changes.keys() - GuildSettings.__dataclass_fields__.keys()
        if unknown:
            raise ValueError(f"unknown settings: {unknown}")
        columns = ", ".join(f"{name} = ?" for name in changes)
        async with self._write() as conn:
            await conn.execute("INSERT OR IGNORE INTO guild_settings (guild_id) VALUES (?)", (guild_id,))
            await conn.execute(
                f"UPDATE guild_settings SET {columns} WHERE guild_id = ?", (*changes.values(), guild_id)
            )

    async def claim_recap(self, guild_id: int, name: str) -> bool:
        """Mark a scheduled recap as posted. False if it already was."""
        async with self._write() as conn:
            cursor = await conn.execute(
                "UPDATE guild_settings SET last_recap = ? WHERE guild_id = ? AND last_recap IS NOT ?",
                (name, guild_id, name),
            )
            return cursor.rowcount == 1

    async def ignored_channels(self, guild_id: int) -> set[int]:
        rows = await self._rows("SELECT channel_id FROM ignored_channels WHERE guild_id = ?", [guild_id])
        return {row[0] for row in rows}

    async def set_channel_ignored(self, guild_id: int, channel_id: int, ignored: bool) -> None:
        await self._set_member("ignored_channels", "channel_id", guild_id, channel_id, ignored)

    async def hidden_words(self, guild_id: int) -> frozenset[str]:
        rows = await self._rows("SELECT word FROM hidden_words WHERE guild_id = ?", [guild_id])
        return frozenset(row[0] for row in rows)

    async def set_word_hidden(self, guild_id: int, word: str, hidden: bool) -> None:
        await self._set_member("hidden_words", "word", guild_id, word, hidden)

    async def _set_member(self, table: str, column: str, guild_id: int, value: int | str, present: bool) -> None:
        async with self._write() as conn:
            if present:
                await conn.execute(f"INSERT OR IGNORE INTO {table} VALUES (?, ?)", (guild_id, value))
            else:
                await conn.execute(f"DELETE FROM {table} WHERE guild_id = ? AND {column} = ?", (guild_id, value))

    # Import

    async def import_progress(self, guild_id: int) -> dict[int, ImportProgress]:
        rows = await self._rows(
            "SELECT channel_id, before_id, scanned, done FROM import_progress WHERE guild_id = ?", [guild_id]
        )
        return {row[0]: ImportProgress(row[1], row[2], bool(row[3])) for row in rows}

    async def save_import_progress(self, guild_id: int, channel_id: int, progress: ImportProgress) -> None:
        async with self._write() as conn:
            await conn.execute(
                "INSERT OR REPLACE INTO import_progress VALUES (?, ?, ?, ?, ?)",
                (guild_id, channel_id, progress.before_id, progress.scanned, progress.done),
            )

    async def clear_import_progress(self, guild_id: int) -> None:
        async with self._write() as conn:
            await conn.execute("DELETE FROM import_progress WHERE guild_id = ?", (guild_id,))
