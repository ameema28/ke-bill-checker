"""Unit tests for the limit rules and the in-memory log store
(app/services/usage_log.py). No database. AC8, AC10, AC11.
"""
import threading
from datetime import datetime, timedelta, timezone

import pytest

from app.services.usage_log import (
    InMemoryLogStore,
    LimitReached,
    limit_reached,
    seconds_until_next_karachi_midnight,
    start_of_day_karachi,
)

UTC = timezone.utc
NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)  # 17:00 in Karachi


class Clock:
    """A settable 'now' for the store."""

    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def test_start_of_day_is_midnight_karachi():
    just_before = datetime(2026, 12, 24, 18, 59, 59, tzinfo=UTC)  # 23:59:59 in Karachi
    midnight = datetime(2026, 12, 24, 19, 0, tzinfo=UTC)  # 00:00 in Karachi

    assert start_of_day_karachi(just_before) == datetime(2026, 12, 23, 19, 0, tzinfo=UTC)
    assert start_of_day_karachi(midnight) == midnight


def test_retry_after_counts_down_to_midnight_karachi():
    # 12:00 UTC = 17:00 PKT, so 7 hours to go.
    assert seconds_until_next_karachi_midnight(NOW) == 7 * 3600


def allowed(**overrides):
    values = dict(spent_today_usd=0.10, calls_last_minute=0, oldest_call_at=None, now=NOW,
                  cap_usd=0.50, max_calls=10)
    values.update(overrides)
    return limit_reached(**values)


def test_under_both_limits_is_allowed():
    assert allowed(calls_last_minute=9) is None


def test_cap_reached_is_refused_until_midnight_karachi():
    refused = allowed(spent_today_usd=0.50)

    assert refused.kind == "daily_cap"
    assert refused.retry_after_s == 7 * 3600


def test_tenth_call_in_a_minute_is_the_last_one_allowed():
    refused = allowed(calls_last_minute=10, oldest_call_at=NOW - timedelta(seconds=45))

    assert refused.kind == "per_minute"
    assert refused.retry_after_s == 15  # the oldest call leaves the window in 15 s


def test_store_refuses_the_eleventh_call_in_a_minute():
    clock = Clock(NOW)
    store = InMemoryLogStore(cap_usd=0.50, max_calls=10, now=clock)
    for _ in range(10):
        store.reserve("gemini", "gemini-3.8-flash")

    with pytest.raises(LimitReached) as caught:
        store.reserve("gemini", "gemini-3.8-flash")

    assert caught.value.kind == "per_minute"


def test_calls_older_than_60_seconds_do_not_count():
    clock = Clock(NOW)
    store = InMemoryLogStore(cap_usd=0.50, max_calls=10, now=clock)
    for _ in range(10):
        store.reserve("gemini", "gemini-3.8-flash")

    clock.now = NOW + timedelta(seconds=61)

    assert store.reserve("gemini", "gemini-3.8-flash") == 11


def test_store_counts_only_todays_cost():
    clock = Clock(datetime(2026, 12, 24, 18, 0, tzinfo=UTC))  # 23:00 in Karachi
    store = InMemoryLogStore(cap_usd=0.50, max_calls=100, now=clock)
    row_id = store.reserve("gemini", "gemini-3.8-flash")
    store.finish(row_id, outcome="ok", latency_ms=900, input_tokens=1, output_tokens=1,
                 cost_usd=0.60)

    with pytest.raises(LimitReached):
        store.reserve("gemini", "gemini-3.8-flash")

    clock.now = datetime(2026, 12, 24, 19, 0, tzinfo=UTC)  # a new day in Karachi
    store.reserve("gemini", "gemini-3.8-flash")


def test_null_cost_counts_as_zero_toward_the_cap():
    store = InMemoryLogStore(cap_usd=0.50, max_calls=100, now=Clock(NOW))
    row_id = store.reserve("gemini", "gemini-3.8-flash")
    store.finish(row_id, outcome="timeout", latency_ms=20000, input_tokens=None,
                 output_tokens=None, cost_usd=None)

    store.reserve("gemini", "gemini-3.8-flash")  # not refused


def test_reserve_writes_a_started_row_and_finish_fills_it_in():
    store = InMemoryLogStore(now=Clock(NOW))

    row_id = store.reserve("claude", "claude-haiku-5-5")
    started = store.rows[0]
    store.finish(row_id, outcome="ok", latency_ms=1500, input_tokens=900, output_tokens=400,
                 cost_usd=0.00029)

    assert (started.outcome, started.latency_ms, started.created_at) == ("started", None, NOW)
    assert store.rows[0].outcome == "ok"
    assert store.rows[0].latency_ms == 1500


def test_reserve_is_all_or_nothing_under_threads():
    # 50 threads at once, limit 10: exactly 10 reservations succeed.
    store = InMemoryLogStore(max_calls=10, now=Clock(NOW))
    results = []
    start = threading.Barrier(50)

    def try_to_reserve():
        start.wait()
        try:
            results.append(store.reserve("gemini", "gemini-3.8-flash"))
        except LimitReached:
            results.append(None)

    threads = [threading.Thread(target=try_to_reserve) for _ in range(50)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sum(result is not None for result in results) == 10
