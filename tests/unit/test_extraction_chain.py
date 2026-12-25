"""Unit tests for the extraction chain (app/services/extraction.py).

Scripted fake providers, a fake clock and an in-memory log store: no network,
no database, no real waiting. AC1, AC4-AC12.
"""
import asyncio
import json
import logging

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.services import extraction
from app.services.extraction import extract, parse_reply, strip_code_fence
from app.services.providers.base import ProviderFailure
from tests.fakes import (
    CHRISTMAS_EVE,
    Crash,
    Fail,
    FakeClock,
    FakeLogStore,
    FakeProvider,
    Hang,
    Ok,
    golden_case,
    ke_bill_reply,
)

SETTINGS = Settings(GEMINI_API_KEY=None, ANTHROPIC_API_KEY=None)


def run(providers, clock, store=None, settings=SETTINGS):
    store = store if store is not None else FakeLogStore()
    return asyncio.run(
        extract(b"\x89PNG fake", "png", providers, store, settings,
                clock=clock, sleep=clock.sleep, now=lambda: CHRISTMAS_EVE)
    )


def expect_error(providers, clock, store=None, settings=SETTINGS):
    with pytest.raises(AppError) as caught:
        run(providers, clock, store, settings)
    return caught.value


def chain(clock, gemini_script, claude_script=()):
    return (FakeProvider("gemini", gemini_script, clock),
            FakeProvider("claude", claude_script, clock))


def order(store):
    return [(row.provider, row.outcome) for row in store.rows]


# --- success and fallback order (AC1, AC5) ---


def test_first_provider_success_makes_one_call():
    clock = FakeClock()
    gemini, claude = chain(clock, [Ok()])
    store = FakeLogStore()

    extraction_result = run([gemini, claude], clock, store)

    assert extraction_result.read_by == "gemini"
    assert extraction_result.result.document_type.value == "ke_bill"
    assert extraction_result.result.bill.previous_reading_date is None
    assert (gemini.calls, claude.calls) == (1, 0)
    assert order(store) == [("gemini", "ok")]


def test_timeout_retries_once_then_falls_back():
    clock = FakeClock()
    gemini, claude = chain(clock, [Fail("timeout"), Fail("timeout")], [Ok()])
    store = FakeLogStore()

    assert run([gemini, claude], clock, store).read_by == "claude"
    assert order(store) == [("gemini", "timeout"), ("gemini", "timeout"), ("claude", "ok")]


@pytest.mark.parametrize("outcome", ["rate_limited", "provider_error", "invalid_output"])
def test_retryable_failure_gets_one_retry_on_the_same_provider(outcome):
    clock = FakeClock()
    gemini, claude = chain(clock, [Fail(outcome), Ok()])

    assert run([gemini, claude], clock).read_by == "gemini"
    assert (gemini.calls, claude.calls) == (2, 0)


@pytest.mark.parametrize("outcome", ["bad_request", "auth_error", "blocked"])
def test_no_retry_on_key_request_or_safety_problems(outcome):
    # 400/401/403/404 and safety blocks: the same request would fail again.
    clock = FakeClock()
    gemini, claude = chain(clock, [Fail(outcome)], [Ok()])
    store = FakeLogStore()

    assert run([gemini, claude], clock, store).read_by == "claude"
    assert gemini.calls == 1
    assert order(store) == [("gemini", outcome), ("claude", "ok")]


def test_busy_provider_waits_one_second_before_its_retry():
    clock = FakeClock()
    gemini, _ = chain(clock, [Fail("rate_limited"), Ok()])

    run([gemini], clock)

    assert clock.sleeps == [1.0]


def test_bad_reply_is_retried_without_waiting():
    clock = FakeClock()
    gemini, _ = chain(clock, [Ok(text="not json"), Ok()])

    assert run([gemini], clock).read_by == "gemini"
    assert clock.sleeps == []


def test_unexpected_exception_counts_as_provider_error(caplog):
    clock = FakeClock()
    gemini, claude = chain(clock, [Crash(), Crash()], [Ok()])
    store = FakeLogStore()

    assert run([gemini, claude], clock, store).read_by == "claude"
    assert order(store)[:2] == [("gemini", "provider_error"), ("gemini", "provider_error")]
    assert "PRIVATE-BUG-DETAIL" not in caplog.text
    assert "error=RuntimeError" in caplog.text


# --- nothing works (AC6) ---


def test_all_providers_fail_gives_503():
    clock = FakeClock()
    gemini, claude = chain(clock, [Fail("auth_error")], [Fail("bad_request")])

    error = expect_error([gemini, claude], clock)

    assert (error.status_code, error.code) == (503, "extraction_unavailable")


def test_no_providers_gives_503_without_touching_the_log():
    store = FakeLogStore()

    error = expect_error([], FakeClock(), store)

    assert error.code == "extraction_unavailable"
    assert store.reserve_calls == 0


def test_provider_without_a_key_is_left_out():
    providers = extraction.build_providers(Settings(GEMINI_API_KEY="g-key", ANTHROPIC_API_KEY=""))

    assert [p.name for p in providers] == ["gemini"]
    assert extraction.build_providers(SETTINGS) == []


def test_both_keys_give_gemini_then_claude():
    settings = Settings(GEMINI_API_KEY="g-key", ANTHROPIC_API_KEY="a-key")

    providers = extraction.build_providers(settings)

    assert [(p.name, p.model) for p in providers] == [
        ("gemini", "gemini-3.8-flash"), ("claude", "claude-haiku-5-5")]


def test_model_without_a_price_is_never_called(caplog):
    clock = FakeClock()
    unpriced = FakeProvider("gemini", [Ok()], clock, model="gemini-99-ultra")
    claude = FakeProvider("claude", [Ok()], clock)

    assert run([unpriced, claude], clock).read_by == "claude"
    assert unpriced.calls == 0
    assert "reason=no_price" in caplog.text


# --- time budget (AC7), fake clock ---


def test_try_timeout_is_20_s_or_the_time_left_if_less():
    clock = FakeClock()
    gemini, claude = chain(clock, [Hang(), Hang()], [Ok()])

    run([gemini, claude], clock)

    # 60 s budget: 20 s, 20 s, then 20 s left for Claude.
    assert gemini.timeouts == [20, 20]
    assert claude.timeouts == [20]


def test_no_try_starts_with_less_than_10_s_left():
    clock = FakeClock()
    # Each failure takes 25 s: after two tries only 10 s are left (allowed),
    # after three only -15 s (not allowed).
    gemini, claude = chain(clock, [Fail("timeout", takes=25), Fail("timeout", takes=25)],
                           [Fail("timeout", takes=25), Ok()])

    error = expect_error([gemini, claude], clock)

    assert error.code == "extraction_unavailable"
    assert claude.timeouts == [10]  # started with exactly 10 s left, capped at 10
    assert claude.calls == 1


def test_whole_request_stops_at_60_s():
    clock = FakeClock()
    gemini, claude = chain(clock, [Hang(), Hang()], [Hang(), Ok()])

    expect_error([gemini, claude], clock)

    assert clock.now <= 60
    assert gemini.calls + claude.calls == 3


def test_real_deadline_stops_a_hanging_call():
    # The one test with real time: proves asyncio.timeout is wired in.
    # 50 ms tries, so it takes about 0.1 s.
    class NeverAnswers:
        name, model = "gemini", "gemini-3.8-flash"

        async def call(self, data, file_type, timeout_s):
            await asyncio.Event().wait()

    settings = Settings(EXTRACT_TRY_TIMEOUT_S=0.05, EXTRACT_MIN_TRY_S=0)
    store = FakeLogStore()

    with pytest.raises(AppError):
        asyncio.run(extract(b"x", "png", [NeverAnswers()], store, settings,
                            now=lambda: CHRISTMAS_EVE))

    assert order(store) == [("gemini", "timeout"), ("gemini", "timeout")]


# --- the log: reserve before calling, finish after (AC8, AC9) ---


def test_every_try_is_logged_failures_too():
    clock = FakeClock()
    gemini, claude = chain(
        clock, [Fail("rate_limited", takes=2), Fail("rate_limited", takes=2)], [Ok(takes=3)])
    store = FakeLogStore()

    run([gemini, claude], clock, store)

    assert [row.outcome for row in store.rows] == ["rate_limited", "rate_limited", "ok"]
    ok_row = store.rows[2]
    assert (ok_row.provider, ok_row.model) == ("claude", "claude-haiku-5-5")
    assert ok_row.latency_ms == 3000
    assert (ok_row.input_tokens, ok_row.output_tokens) == (2000, 1000)
    # 2,000 * 0.10 / 1M + 1,000 * 0.50 / 1M
    assert ok_row.cost_usd == pytest.approx(0.0007)


def test_timed_out_try_has_no_tokens_and_no_cost():
    clock = FakeClock()
    gemini, _ = chain(clock, [Hang(), Ok()])
    store = FakeLogStore()

    run([gemini], clock, store)

    timed_out = store.rows[0]
    assert timed_out.outcome == "timeout"
    assert (timed_out.input_tokens, timed_out.output_tokens, timed_out.cost_usd) == (None, None, None)


def test_bad_reply_keeps_its_billed_tokens():
    clock = FakeClock()
    gemini, _ = chain(clock, [Ok(text="not json"), Ok()])
    store = FakeLogStore()

    run([gemini], clock, store)

    assert store.rows[0].outcome == "invalid_output"
    assert store.rows[0].cost_usd is not None


def test_retries_reserve_their_own_row():
    clock = FakeClock()
    gemini, _ = chain(clock, [Fail("timeout"), Ok()])
    store = FakeLogStore()

    run([gemini], clock, store)

    assert store.reserve_calls == 2
    assert len({row.id for row in store.rows}) == 2


# --- limits (AC10, AC11) ---


def test_cap_reached_gives_429_and_no_call():
    clock = FakeClock()
    store = FakeLogStore(cap_usd=0.0)
    gemini, _ = chain(clock, [Ok()])

    error = expect_error([gemini], clock, store)

    assert (error.status_code, error.code) == (429, "daily_cap_reached")
    assert int(error.headers["Retry-After"]) == 7 * 3600  # 17:00 PKT -> midnight
    assert gemini.calls == 0


def test_per_minute_limit_gives_429_and_no_call():
    clock = FakeClock()
    store = FakeLogStore(max_calls=0)
    gemini, _ = chain(clock, [Ok()])

    error = expect_error([gemini], clock, store)

    assert (error.status_code, error.code) == (429, "too_many_requests")
    assert "Retry-After" in error.headers
    assert gemini.calls == 0


def test_limit_reached_during_the_chain_stops_it_with_503():
    # The first try is allowed; the retry would be the 2nd call in a minute.
    clock = FakeClock()
    store = FakeLogStore(max_calls=1)
    gemini, claude = chain(clock, [Fail("timeout"), Ok()], [Ok()])

    error = expect_error([gemini, claude], clock, store)

    assert (error.status_code, error.code) == (503, "extraction_unavailable")
    assert (gemini.calls, claude.calls) == (1, 0)


# --- database trouble (AC12) ---


def test_database_down_before_the_first_call_gives_503_and_no_call():
    clock = FakeClock()
    gemini, _ = chain(clock, [Ok()])

    error = expect_error([gemini], clock, FakeLogStore(fail_reserve_at=1))

    assert (error.status_code, error.code) == (503, "database_unavailable")
    assert gemini.calls == 0


def test_database_down_before_a_retry_stops_without_calling():
    clock = FakeClock()
    gemini, _ = chain(clock, [Fail("timeout"), Ok()])

    error = expect_error([gemini], clock, FakeLogStore(fail_reserve_at=2))

    assert error.code == "database_unavailable"
    assert gemini.calls == 1


def test_finish_failing_after_a_good_read_still_returns_the_result(caplog):
    clock = FakeClock()
    gemini, _ = chain(clock, [Ok()])

    extraction_result = run([gemini], clock, FakeLogStore(fail_finish=True))

    assert extraction_result.read_by == "gemini"
    assert "request_log_finish_failed" in caplog.text
    assert "error=ConnectionError" in caplog.text


# --- logs (AC8, AC12) ---


def test_log_lines_hold_no_bill_values_or_error_text(caplog):
    caplog.set_level(logging.DEBUG)
    clock = FakeClock()
    bill = golden_case("dev-01")["bill"]
    # A reply that fails the schema: a Pydantic message would repeat its values.
    broken = json.dumps({"document_type": "ke_bill",
                         "bill": {**bill, "due_date": "PRIVATE-VALUE-123"}})
    gemini, claude = chain(clock, [Ok(text=broken), Ok(text=broken)],
                           [Fail("auth_error", key_problem=True, detail="status=401"), ])

    expect_error([gemini, claude], clock)

    assert "PRIVATE-VALUE-123" not in caplog.text
    assert "42891" not in caplog.text  # dev-01's current meter reading
    assert "error=ValidationError" in caplog.text
    assert "status=401 key_problem=yes" in caplog.text


# --- reply checks ---


def test_previous_reading_date_from_the_ai_is_dropped():
    raw = json.loads(ke_bill_reply())
    raw["bill"]["previous_reading_date"] = "2026-08-03"

    result = parse_reply(json.dumps(raw))

    assert result.bill.previous_reading_date is None


@pytest.mark.parametrize("document_type", ["other_bill", "not_a_bill"])
def test_not_a_ke_bill_returns_no_bill(document_type):
    raw = json.loads(ke_bill_reply())
    raw["document_type"] = document_type

    result = parse_reply(json.dumps(raw))

    assert result.document_type.value == document_type
    assert result.bill is None


def test_ke_bill_without_figures_is_invalid_output():
    with pytest.raises(ProviderFailure) as caught:
        parse_reply('{"document_type": "ke_bill", "bill": null}')

    assert caught.value.outcome == "invalid_output"


@pytest.mark.parametrize("text", ["not json", "[1, 2]", '{"document_type": "invoice"}',
                                  '{"document_type": "ke_bill", "bill": {"name": "X"}}'])
def test_reply_failing_the_schema_is_invalid_output(text):
    # The last one: a personal field is refused by extra="forbid".
    with pytest.raises(ProviderFailure) as caught:
        parse_reply(text)

    assert caught.value.outcome == "invalid_output"


def failure_detail(raw: dict) -> str:
    with pytest.raises(ProviderFailure) as caught:
        parse_reply(json.dumps(raw))
    return caught.value.detail


def test_schema_failure_names_the_field_and_error_type_but_not_the_value():
    raw = json.loads(ke_bill_reply())
    raw["bill"]["bill_month"] = "SECRET-MONTH-99"

    detail = failure_detail(raw)

    assert detail == "error=ValidationError fields=bill.bill_month:string_pattern_mismatch"
    assert "SECRET-MONTH-99" not in detail


def test_list_positions_are_part_of_the_path():
    raw = json.loads(ke_bill_reply())
    raw["bill"]["charge_rows"][1]["amount"] = "PRIVATE-AMOUNT"

    assert failure_detail(raw).endswith("fields=bill.charge_rows.1.amount:float_parsing")


def test_unknown_extra_field_is_logged_without_its_name_or_value():
    raw = json.loads(ke_bill_reply())
    raw["bill"]["Ali_Khan_CNIC"] = "42101-1234567-1"

    detail = failure_detail(raw)

    assert detail.endswith("fields=extra_forbidden")
    assert "Ali_Khan" not in detail
    assert "42101" not in detail


def test_only_the_first_five_problems_are_listed():
    raw = json.loads(ke_bill_reply())
    for field in ("issue_date", "due_date", "reading_date", "sanctioned_load_kw",
                  "connected_load_kw", "opening_balance", "previous_dues"):
        raw["bill"][field] = "PRIVATE"

    detail = failure_detail(raw)

    assert detail.count(":") == 5
    assert detail.endswith(",+2_more")
    assert "PRIVATE" not in detail


def test_schema_failure_log_line_holds_no_value_or_unknown_name(caplog):
    caplog.set_level(logging.DEBUG)
    clock = FakeClock()
    raw = json.loads(ke_bill_reply())
    raw["bill"]["due_date"] = "PRIVATE-DATE-777"
    raw["bill"]["consumer_no_LP123456"] = "LP123456"
    broken = json.dumps(raw)
    gemini, claude = chain(clock, [Ok(text=broken), Ok(text=broken)])

    expect_error([gemini, claude], clock)

    assert "fields=bill.due_date:date_from_datetime_parsing,extra_forbidden" in caplog.text
    assert "PRIVATE-DATE-777" not in caplog.text
    assert "LP123456" not in caplog.text


def test_code_fence_is_removed():
    assert strip_code_fence('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert strip_code_fence('{"a": 1}') == '{"a": 1}'
