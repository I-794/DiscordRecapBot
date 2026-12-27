"""Picks a personality title from someone's stats.

Each rule has a goal to hit. Whoever beats several goals gets the title they beat by the most.
To add a title, add a line to the list in pick_title.
"""

from dataclasses import dataclass

from .db import Totals

MIN_MESSAGES = 50
# Beating a goal by more than this doesn't help, so a huge streak can't always win.
MAX_STRENGTH = 3.0


@dataclass(frozen=True)
class Title:
    name: str
    reason: str
    color: str


def pick_title(totals: Totals, by_hour: dict[int, int], active_days: int, streak: int) -> Title:
    messages = totals.messages
    if messages < MIN_MESSAGES:
        return Title("The Newcomer", "Just getting started", "#338ced")

    night = sum(by_hour.get(hour, 0) for hour in range(0, 5)) / messages
    morning = sum(by_hour.get(hour, 0) for hour in range(5, 9)) / messages
    words_each = totals.words / messages
    questions = totals.questions / messages
    caps = totals.all_caps / messages
    emojis = totals.emojis / messages
    per_day = messages / max(active_days, 1)

    # (how strongly it fits, title). 1.0 or more means the goal was hit.
    options = [
        (night / 0.25, Title("The Night Owl", f"{night:.0%} of messages sent between midnight and 5 AM", "#9887ef")),
        (morning / 0.25, Title("The Early Bird", f"{morning:.0%} of messages sent between 5 and 9 AM", "#d28e05")),
        (per_day / 40, Title("The Yapper", f"{per_day:,.0f} messages on an average active day", "#e24d8b")),
        (words_each / 15, Title("The Novelist", f"{words_each:.0f} words in an average message", "#338ced")),
        (
            2.5 / max(words_each, 0.5),
            Title("The One-Word Wonder", f"Only {words_each:.1f} words in an average message", "#00a888"),
        ),
        (questions / 0.25, Title("The Question Master", f"{questions:.0%} of messages ask a question", "#00a888")),
        (caps / 0.15, Title("The Caps Lock Warrior", f"{caps:.0%} of messages are in all caps", "#eb6263")),
        (emojis / 0.75, Title("The Emoji Addict", f"{emojis:.1f} emojis in an average message", "#e76624")),
        (streak / 14, Title("The Streak Master", f"Chatted {streak} days in a row", "#0aac23")),
    ]
    strength, title = max(options, key=lambda option: min(option[0], MAX_STRENGTH))
    if strength < 1:
        return Title("The Regular", "A little bit of everything", "#338ced")
    return title
