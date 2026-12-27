"""Turns message text into counts. Nothing in here knows about Discord or the database."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import emoji

DATA_DIR = Path(__file__).parent / "data"
MAX_WORD_LENGTH = 30

CUSTOM_EMOJI = re.compile(r"<a?:\w+:\d+>")
# Things that are not really words: code, links, emails, and Discord's <...> tags
# (mentions, channels, timestamps, slash commands).
NOT_WORDS = re.compile(
    r"```.*?```|`[^`\n]*`|\w+://\S+|www\.\S+|\S+@\S+\.\w+|<(?:@[!&]?|#|t:|id:|/)[^>\s][^>]*>",
    re.DOTALL,
)


@dataclass(frozen=True)
class MessageCounts:
    words: Counter[str]
    is_question: bool
    is_all_caps: bool
    emojis: int

    @property
    def total_words(self) -> int:
        return self.words.total()


def count_message(text: str) -> MessageCounts:
    text = NOT_WORDS.sub(" ", text)
    emojis = len(CUSTOM_EMOJI.findall(text)) + emoji.emoji_count(text)
    text = CUSTOM_EMOJI.sub(" ", text)
    text = emoji.replace_emoji(text, " ")

    letters = [c for c in text if c.isupper() or c.islower()]
    return MessageCounts(
        words=Counter(split_words(text)),
        is_question=any(mark in text for mark in "?\uff1f\u061f"),  # Latin, Chinese/Japanese, Arabic
        # Short shouts like "OK" or "LOL" don't count as yelling.
        is_all_caps=len(letters) >= 5 and all(c.isupper() for c in letters),
        emojis=emojis,
    )


def split_words(text: str) -> list[str]:
    """Split text into lowercase words. Works for any alphabet that puts spaces between words."""
    text = unicodedata.normalize("NFKC", text).lower().replace("\u2019", "'")
    # Keep letters, numbers, accents, and apostrophes. Everything else splits words.
    kept = "".join(c if c == "'" or unicodedata.category(c)[0] in "LMN" else " " for c in text)
    words = (word.strip("'") for word in kept.split())
    return [w for w in words if len(w) <= MAX_WORD_LENGTH and any(c.isalpha() for c in w)]


def load_word_list(filename: str) -> frozenset[str]:
    lines = (DATA_DIR / filename).read_text(encoding="utf-8").splitlines()
    return frozenset(line.strip().lower() for line in lines if line.strip() and not line.startswith("#"))


STOPWORDS = load_word_list("stopwords.txt")
HIDDEN_WORDS = load_word_list("hidden_words.txt")


def is_hidden(word: str, server_hidden: frozenset[str] = frozenset()) -> bool:
    """True for words that should never be displayed, including simple plurals of them."""
    forms = {word, word.removesuffix("'s"), word.removesuffix("s")}
    return not forms.isdisjoint(HIDDEN_WORDS) or not forms.isdisjoint(server_hidden)


def is_interesting(word: str, server_hidden: frozenset[str] = frozenset()) -> bool:
    """True for words worth putting in a top words list."""
    return word not in STOPWORDS and not is_hidden(word, server_hidden)
