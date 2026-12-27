import itertools
from datetime import datetime, timezone

import pytest

from recapbot.counting import count_message
from recapbot.db import Database, NewMessage

GUILD = 1
message_ids = itertools.count(1000)


@pytest.fixture
async def db():
    database = await Database.open(":memory:")
    yield database
    await database.close()


def message(text="hello world", user=10, day="2026-12-01", hour=12, id=None):
    created = datetime.fromisoformat(day).replace(hour=hour, tzinfo=timezone.utc)
    return NewMessage(id or next(message_ids), user, created, count_message(text))
