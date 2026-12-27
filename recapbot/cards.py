"""Draws the recap images with Pillow.

Positions are written for a 1200x675 card, then everything is drawn at twice that size so it looks
sharp on phones.
"""

import io
import unicodedata
from functools import cache
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .periods import format_day
from .stats import Recap, ServerRecap, Signature
from .text import plural

WIDTH, HEIGHT, SCALE = 1200, 675, 2
MARGIN = 56

BACKGROUND = "#17151f"
TEXT = "#f4f2fa"
MUTED = "#a9a5b8"
LINE = "#35313f"
SERVER_COLOR = "#338ced"
ON_COLOR = "#17151f"  # text on top of the colored panel

FONT_DIR = Path(__file__).parent / "assets" / "fonts"
POPPINS = {"regular": "Poppins-Regular.ttf", "semibold": "Poppins-SemiBold.ttf", "bold": "Poppins-Bold.ttf"}
NOTO = "NotoSans.ttf"  # covers Cyrillic, Greek, and other letters Poppins doesn't have
NOTO_WEIGHTS = {"regular": 400, "semibold": 600, "bold": 700}


# Fonts


@cache
def letters_in(filename: str) -> frozenset[int]:
    with TTFont(FONT_DIR / filename) as font:
        return frozenset(font.getBestCmap())


def font_file(text: str, weight: str) -> str | None:
    """The first font that has every letter in the text, or None."""
    for filename in (POPPINS[weight], NOTO):
        if all(ord(c) in letters_in(filename) for c in text):
            return filename
    return None


@cache
def load_font(filename: str, weight: str, size: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(FONT_DIR / filename, size * SCALE)
    if filename == NOTO:
        font.set_variation_by_axes(
            [NOTO_WEIGHTS[weight] if axis["name"] in (b"Weight", "Weight") else axis["default"]
             for axis in font.get_variation_axes()]
        )
    return font


def can_draw(text: str) -> bool:
    return font_file(text, "bold") is not None


def drawable_name(name: str, fallback: str) -> str:
    """Remove emojis and other characters the fonts don't have. Fancy lettering becomes plain letters."""
    plain = unicodedata.normalize("NFKC", name)
    kept = "".join(c for c in plain if can_draw(c))
    kept = " ".join(kept.split())
    return kept if any(c.isalnum() for c in kept) else fallback


# Drawing


class Card:
    def __init__(self):
        self.image = Image.new("RGB", (WIDTH * SCALE, HEIGHT * SCALE), BACKGROUND)
        self.draw = ImageDraw.Draw(self.image)

    def text(
        self, x: int, y: int, text: str, size: int, *, weight="regular", color=TEXT, max_width=None, anchor="ls",
        min_size=None,
    ) -> None:
        """Draw one line of text with its baseline at y. Text that's too wide shrinks, then gets cut off."""
        filename = font_file(text, weight) or NOTO
        font = load_font(filename, weight, size)
        if max_width is not None:
            limit = max_width * SCALE
            while size > (min_size or size) and font.getlength(text) > limit:
                size -= 2
                font = load_font(filename, weight, size)
            if font.getlength(text) > limit:
                while text and font.getlength(text + "...") > limit:
                    text = text[:-1]
                text = text.rstrip() + "..."
        self.draw.text((x * SCALE, y * SCALE), text, font=font, fill=color, anchor=anchor)

    def box(self, x0: float, y0: float, x1: float, y1: float, color: str, radius: float = 0, corners=None) -> None:
        self.draw.rounded_rectangle(
            (x0 * SCALE, y0 * SCALE, x1 * SCALE - 1, y1 * SCALE - 1), radius * SCALE, fill=color, corners=corners
        )

    def avatar(self, x: int, y: int, size: int, picture: bytes | None, name: str, color: str) -> None:
        pixels = size * SCALE
        # Draw the circle bigger and shrink it, so the edge is smooth.
        mask = Image.new("L", (pixels * 4, pixels * 4), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, pixels * 4 - 1, pixels * 4 - 1), fill=255)
        mask = mask.resize((pixels, pixels), Image.Resampling.LANCZOS)

        circle = Image.new("RGB", (pixels, pixels), color)
        if picture is not None:
            with Image.open(io.BytesIO(picture)) as opened:
                fitted = ImageOps.fit(opened.convert("RGBA"), (pixels, pixels), Image.Resampling.LANCZOS)
            circle.paste(BACKGROUND, (0, 0, pixels, pixels))
            circle.paste(fitted, (0, 0), fitted)
        self.image.paste(circle, (x * SCALE, y * SCALE), mask)
        if picture is None:
            center = x + size // 2
            self.text(center, y + size // 2, name[0].upper(), size // 2, weight="bold", color=ON_COLOR, anchor="mm")

    def header(self, picture: bytes | None, name: str, title: str, detail: str, period: str, color: str) -> None:
        self.avatar(MARGIN, 44, 112, picture, name, color)
        left = MARGIN + 112 + 28
        self.text(left, 84, name, 40, weight="bold", max_width=620)
        self.text(left, 122, title, 28, weight="semibold", max_width=800)
        self.text(left, 153, detail, 20, color=MUTED, max_width=800)
        self.text(WIDTH - MARGIN, 84, period, 22, color=MUTED, anchor="rs")

    def word_bars(self, words: list[tuple[str, int]], color: str) -> None:
        """Up to five words, with bars showing how often each one was used."""
        self.text(MARGIN, 224, "Top words", 22, color=MUTED)
        words = [(word, count) for word, count in words if can_draw(word)][:5]
        if not words:
            self.text(MARGIN, 280, "No standout words yet. Keep chatting.", 24)
            return
        bar_left, bar_right = MARGIN + 208, 600
        for i, (word, count) in enumerate(words):
            middle = 266 + i * 50
            self.text(MARGIN, middle + 9, word, 26, weight="semibold", max_width=192)
            end = bar_left + max(8, (bar_right - bar_left) * count / words[0][1])
            self.box(bar_left, middle - 10, end, middle + 10, color, radius=4, corners=(False, True, True, False))
            self.text(round(end) + 14, middle + 8, short_number(count), 22)

    def figures(self, figures: list[tuple[str, str]]) -> None:
        """The row of big numbers along the bottom."""
        self.box(MARGIN, 530, WIDTH - MARGIN, 531, LINE)
        width = (WIDTH - 2 * MARGIN) // len(figures)
        for i, (label, value) in enumerate(figures):
            x = MARGIN + i * width
            self.text(x, 592, value, 42, weight="bold", max_width=width - 20, min_size=24)
            self.text(x, 626, label, 20, color=MUTED)

    def png(self) -> bytes:
        output = io.BytesIO()
        self.image.save(output, "PNG")
        return output.getvalue()


def short_number(number: int) -> str:
    return f"{number:,}" if number < 1_000_000 else f"{number / 1_000_000:.1f}M"


def format_hour(hour: int) -> str:
    return f"{hour % 12 or 12} {'AM' if hour < 12 else 'PM'}"


def describe_signature(signature: Signature) -> list[str]:
    if signature.ratio is None:
        return ["Nobody else here", "has said it at all"]
    ratio = f"{signature.ratio:.1f}" if signature.ratio < 3 else f"{signature.ratio:,.0f}"
    return [f"Used {ratio}x as often as", "the rest of the server"]


def draw_recap(recap: Recap, name: str, picture: bytes | None) -> bytes:
    """Make someone's personal card. Returns a PNG."""
    card, color = Card(), recap.title.color
    card.header(picture, name, recap.title.name, recap.title.reason, recap.period.label, color)
    card.word_bars(recap.top_words, color)

    left, right = 736, WIDTH - MARGIN
    card.box(left, 196, right, 490, color, radius=24)
    card.text(left + 32, 244, "Signature word", 22, weight="semibold", color=ON_COLOR)
    signature = next((s for s in recap.signatures if can_draw(s.word)), None)
    if signature:
        word, lines = signature.word, describe_signature(signature)
    else:
        word, lines = "None yet", ["Find a word nobody", "else here uses"]
    width = right - left - 64
    card.text(left + 32, 354, word, 72, weight="bold", color=ON_COLOR, max_width=width, min_size=30)
    for i, line in enumerate(lines):
        card.text(left + 32, 422 + i * 32, line, 22, weight="semibold", color=ON_COLOR)

    card.figures(
        [
            ("Messages", short_number(recap.totals.messages)),
            ("Words", short_number(recap.totals.words)),
            ("Longest streak", plural(recap.streak, "day")),
            ("Busiest hour", format_hour(recap.peak_hour)),
        ]
    )
    return card.png()


def draw_server_recap(recap: ServerRecap, name: str, people: list[tuple[str, int]], picture: bytes | None) -> bytes:
    """Make the whole server's card. people is (name, messages), most active first. Returns a PNG."""
    card = Card()
    detail = f"{people[0][0]} led the chat with {plural(people[0][1], 'message')}" if people else ""
    card.header(picture, name, "Server recap", detail, recap.period.label, SERVER_COLOR)
    card.word_bars(recap.top_words, SERVER_COLOR)

    left, right = 736, WIDTH - MARGIN
    card.box(left, 196, right, 490, SERVER_COLOR, radius=24)
    card.text(left + 32, 244, "Most messages", 22, weight="semibold", color=ON_COLOR)
    for i, (person, messages) in enumerate(people):
        y = 294 + i * 40
        card.text(left + 32, y, person, 24, weight="bold", color=ON_COLOR, max_width=230)
        card.text(right - 32, y, short_number(messages), 24, weight="semibold", color=ON_COLOR, anchor="rs")

    card.figures(
        [
            ("Messages", short_number(recap.totals.messages)),
            ("Words", short_number(recap.totals.words)),
            ("People chatting", short_number(recap.people)),
            ("Busiest day", format_day(recap.busiest_day)),
        ]
    )
    return card.png()
