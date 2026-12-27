"""Makes sample cards from made-up chat, so you can work on the design without Discord.

Run with: python -m recapbot.demo
The images go in the demo_cards folder.
"""

import asyncio
import itertools
import random
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from .cards import draw_recap, draw_server_recap, drawable_name
from .counting import count_message
from .db import Database, NewMessage
from .periods import recent
from .stats import build_recap, build_server_recap

OUTPUT = Path("demo_cards")
GUILD = 1
SHARED = "bro game pizza homework lunch tomorrow actually music movie weekend practice funny literally".split()

# id: (display name, username, messages, favorite words, favorite hours, words per message)
PEOPLE = {
    1: ("Alex", "alex", 1200, ["literally", "bro", "game"], [22, 23, 0, 1, 2], 7),
    2: ("\U0001d4d2\U0001d4ea\U0001d4fc\U0001d4ee\U0001d502 \u2728 the one with a really long display name", "casey", 900,
        ["supercalifragilisticexpialido", "actually", "pineapple"], [6, 7, 8, 16], 18),
    3: ("\u041c\u0438\u0448\u0430", "misha", 400, ["\u043f\u0440\u0438\u0432\u0435\u0442", "pizza"], [15, 16, 17], 2),
    4: ("\U0001f525\U0001f525\U0001f525", "sam_99", 12, ["hello"], [12], 3),
}


async def fill_with_fake_chat(db: Database, today: datetime) -> None:
    rng = random.Random(7)
    ids = itertools.count(1)
    messages = []
    for user_id, (_, _, amount, favorites, hours, length) in PEOPLE.items():
        for _ in range(amount):
            day = (today - timedelta(days=int(rng.triangular(0, 29, 0)))).date()
            words = rng.choices(favorites + SHARED + ["the", "and", "is"] * 4, k=max(1, round(rng.gauss(length, 2))))
            words += rng.choices([favorites[0], ""], weights=[1, 5])
            when = datetime.combine(day, time(rng.choice(hours)), timezone.utc)
            messages.append(NewMessage(next(ids), user_id, when, count_message(" ".join(words))))
    await db.record_messages(GUILD, messages)


async def main() -> None:
    OUTPUT.mkdir(exist_ok=True)
    today = datetime.now(timezone.utc)
    db = await Database.open(":memory:")
    try:
        await fill_with_fake_chat(db, today)
        period = recent("month", today.date())
        for user_id, (name, username, *_) in PEOPLE.items():
            recap = await build_recap(db, GUILD, user_id, period)
            path = OUTPUT / f"recap_{username}.png"
            path.write_bytes(draw_recap(recap, drawable_name(name, username), None))
            print(f"Made {path}")

        server = await build_server_recap(db, GUILD, period)
        people = [(drawable_name(*PEOPLE[user_id][:2]), messages) for user_id, messages in server.top_people]
        path = OUTPUT / "server_recap.png"
        path.write_bytes(draw_server_recap(server, "The Lunch Table", people, None))
        print(f"Made {path}")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
