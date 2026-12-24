"""Unit tests for the price table and cost function (app/services/costs.py). AC9."""
from datetime import datetime, timedelta, timezone

import pytest

from app.services.costs import PRICES, cost_usd, has_price, karachi_day, price_for

UTC = timezone.utc
CHRISTMAS_EVE = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
# Midnight 1 Jan 2027 in Karachi (UTC+5) is 19:00 UTC on 31 Dec 2026.
NEW_YEAR_IN_KARACHI = datetime(2026, 12, 31, 19, 0, tzinfo=UTC)


def test_gemini_cost_counts_thinking_tokens_as_output():
    # The adapter passes output = candidates + thoughts; here 400 + 600.
    cost = cost_usd("gemini-3.8-flash", 2_000, 400 + 600, CHRISTMAS_EVE)

    # 2,000 * 0.75 / 1M + 1,000 * 3.75 / 1M
    assert cost == pytest.approx(0.00525)


def test_gemini_price_doubles_at_midnight_karachi_on_1_january():
    one_second_before = NEW_YEAR_IN_KARACHI - timedelta(seconds=1)

    assert cost_usd("gemini-3.8-flash", 1_000_000, 0, one_second_before) == 0.75
    assert cost_usd("gemini-3.8-flash", 1_000_000, 0, NEW_YEAR_IN_KARACHI) == 1.50
    assert cost_usd("gemini-3.8-flash", 0, 1_000_000, NEW_YEAR_IN_KARACHI) == 7.50


def test_karachi_day_changes_at_19_00_utc():
    assert str(karachi_day(NEW_YEAR_IN_KARACHI - timedelta(seconds=1))) == "2026-12-31"
    assert str(karachi_day(NEW_YEAR_IN_KARACHI)) == "2027-01-01"


def test_claude_price_depends_on_prompt_size():
    small = cost_usd("claude-haiku-5-5", 100_000, 1_000, CHRISTMAS_EVE)
    large = cost_usd("claude-haiku-5-5", 100_001, 1_000, CHRISTMAS_EVE)

    # abs=1e-6: costs are rounded to 6 decimals (0.0525005 is stored as 0.0525).
    assert small == pytest.approx(100_000 * 0.10 / 1e6 + 1_000 * 0.50 / 1e6, abs=1e-6)
    assert large == pytest.approx(100_001 * 0.50 / 1e6 + 1_000 * 2.50 / 1e6, abs=1e-6)


@pytest.mark.parametrize("input_tokens, output_tokens", [(None, 10), (10, None), (None, None)])
def test_unknown_token_counts_give_no_cost(input_tokens, output_tokens):
    # After a timeout nobody knows what was used: null, never a guess.
    assert cost_usd("gemini-3.8-flash", input_tokens, output_tokens, CHRISTMAS_EVE) is None


def test_unknown_model_has_no_price():
    assert not has_price("gemini-99-ultra", CHRISTMAS_EVE)
    assert cost_usd("gemini-99-ultra", 10, 10, CHRISTMAS_EVE) is None


def test_default_models_have_a_price_today():
    assert has_price("gemini-3.8-flash", CHRISTMAS_EVE)
    assert has_price("claude-haiku-5-5", CHRISTMAS_EVE)


def test_time_without_zone_is_refused():
    with pytest.raises(ValueError, match="timezone-aware"):
        price_for("gemini-3.8-flash", datetime(2026, 12, 24, 12, 0))


@pytest.mark.parametrize("model", sorted({price.model for price in PRICES}))
def test_price_periods_never_overlap(model):
    # Two rows for the same day and prompt size would make the cost depend
    # on the order of the table.
    day = datetime(2026, 1, 1, tzinfo=UTC)
    for _ in range(3 * 365):
        for tokens in (0, 100_000, 100_001, 10_000_000):
            matching = [p for p in PRICES if p.model == model and p.covers(karachi_day(day), tokens)]
            assert len(matching) <= 1
        day += timedelta(days=1)
