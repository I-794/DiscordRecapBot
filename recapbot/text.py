"""Small helpers for wording messages."""


def plural(amount: int, unit: str) -> str:
    """plural(1, "day") is "1 day" and plural(1200, "day") is "1,200 days"."""
    return f"{amount:,} {unit}" if amount == 1 else f"{amount:,} {unit}s"
