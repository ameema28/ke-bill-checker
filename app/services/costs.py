"""What one AI call cost, in US dollars, from a dated price table (ADR-018).

Pure functions: no network, no database, no clock of their own (the time is
passed in), so every rule is easy to test.

Sources, checked 24 Dec 2026 (prices per 1 million tokens):
- Gemini: https://aistudio.google.com/docs/pricing
  ("Output price (including thinking tokens)")
- Claude: https://platform.claude.com/docs/en/about-claude/pricing

Price dates are read in Asia/Karachi. Google does not say in which time zone
its 1 January 2027 change happens. Karachi (UTC+5) is ahead of UTC and of US
Pacific time, so we switch to the higher price before Google can: we may
overstate a cost for a few hours, but never understate it. Our daily cap also
starts at 00:00 Asia/Karachi.
"""
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

KARACHI = ZoneInfo("Asia/Karachi")


@dataclass(frozen=True)
class Price:
    """One row of the price table: a model's price over a period of days."""

    model: str
    input_per_million: float  # US dollars per 1M input tokens
    output_per_million: float  # US dollars per 1M output tokens (thinking included)
    valid_from: date | None = None  # first day (Karachi), None = since always
    valid_to: date | None = None  # last day (Karachi), included; None = no end yet
    # Some prices depend on the prompt's size (Claude: up to / over 100K tokens).
    min_prompt_tokens: int = 0
    max_prompt_tokens: int | None = None

    def covers(self, day: date, input_tokens: int) -> bool:
        if self.valid_from is not None and day < self.valid_from:
            return False
        if self.valid_to is not None and day > self.valid_to:
            return False
        if input_tokens < self.min_prompt_tokens:
            return False
        return self.max_prompt_tokens is None or input_tokens <= self.max_prompt_tokens


PRICES: tuple[Price, ...] = (
    Price("gemini-3.8-flash", 0.75, 3.75, valid_to=date(2026, 12, 31)),
    Price("gemini-3.8-flash", 1.50, 7.50, valid_from=date(2027, 1, 1)),
    Price("claude-haiku-5-5", 0.10, 0.50, max_prompt_tokens=100_000),
    Price("claude-haiku-5-5", 0.50, 2.50, min_prompt_tokens=100_001),
)


def karachi_day(at: datetime) -> date:
    """The calendar day in Karachi at this moment.

    Example: karachi_day(2026-12-31 19:00 UTC) -> 2027-01-01 (it is midnight in Karachi).
    """
    if at.tzinfo is None:
        # A time without a zone is ambiguous: refuse it rather than guess.
        raise ValueError("Pass a timezone-aware time, e.g. datetime.now(timezone.utc).")
    return at.astimezone(KARACHI).date()


def price_for(model: str, at: datetime, input_tokens: int = 0) -> Price | None:
    """The price row for this model at this moment, or None if we have none."""
    day = karachi_day(at)
    for price in PRICES:
        if price.model == model and price.covers(day, input_tokens):
            return price
    return None


def has_price(model: str, at: datetime) -> bool:
    """True if we can work out what this model costs today.

    A model without a price is never called: its calls would cost money that
    the daily cap could not count.
    """
    return price_for(model, at) is not None


def cost_usd(
    model: str, input_tokens: int | None, output_tokens: int | None, at: datetime
) -> float | None:
    """Cost of one call in US dollars, rounded to 6 decimals.

    Returns None when a token count is unknown (for example after a timeout)
    or the model has no price: an unknown cost is never invented.

    Example (Gemini, 24 Dec 2026, 2,000 input tokens, 1,000 output tokens):
        2,000 / 1M * 0.75 + 1,000 / 1M * 3.75 = 0.0015 + 0.00375 = 0.00525
    """
    if input_tokens is None or output_tokens is None:
        return None
    price = price_for(model, at, input_tokens)
    if price is None:
        return None
    cost = (
        input_tokens / 1_000_000 * price.input_per_million
        + output_tokens / 1_000_000 * price.output_per_million
    )
    return round(cost, 6)
