"""Read a bill with AI: provider chain, retries, time budget, logging (ADR-018).

extract() tries Gemini, then Claude. Each try:
  1. checks the time budget (no try starts with less than 10 s left),
  2. reserves a log row (this also checks the daily cap and per-minute limit),
  3. calls the provider with a hard deadline of min(20 s, time left),
  4. checks the reply against our schema (the second lock after the AI's own),
  5. fills in the log row with outcome, time, tokens and cost.
A timeout, 429, 5xx or bad reply gets one more try on the same provider; a
key or request problem, or a safety block, goes straight to the next one.

The clock, sleep and "now" are passed in, so tests run the whole chain with a
fake clock and no real waiting.
"""
import asyncio
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Awaitable, Callable

from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import AppError
from app.schemas import (
    BillRecord,
    ChargeRow,
    DocumentType,
    ExtractionResult,
    MeterRow,
    UsageMonth,
)
from app.services.costs import cost_usd, has_price
from app.services.prompt import USER_TYPED_FIELDS
from app.services.providers.base import (
    BACKOFF_OUTCOMES,
    RETRY_OUTCOMES,
    UNKNOWN_USAGE,
    Outcome,
    Provider,
    ProviderFailure,
    Usage,
)
from app.services.usage_log import LimitReached, LogStore, LogStoreUnavailable, utc_now

logger = logging.getLogger("ke_bill_checker")

TRIES_PER_PROVIDER = 2  # the first try plus one retry
RETRY_BACKOFF_S = 1.0  # short wait before retrying a busy or broken provider


@dataclass(frozen=True)
class Extraction:
    result: ExtractionResult
    read_by: str  # name of the provider that read the bill


# --- errors the user can see (fixed sentences, nothing from the bill) ---


def extraction_unavailable() -> AppError:
    return AppError(
        "extraction_unavailable",
        "We couldn't read your bill right now. Please try again in a few minutes.",
        503,
    )


def database_unavailable() -> AppError:
    return AppError(
        "database_unavailable",
        "The bill reader is paused because we can't check today's usage limit. "
        "Please try again in a few minutes.",
        503,
    )


def limit_error(limit: LimitReached) -> AppError:
    headers = {"Retry-After": str(limit.retry_after_s)}
    if limit.kind == "daily_cap":
        return AppError(
            "daily_cap_reached",
            "Today's limit for reading bills has been reached. "
            "Please try again after midnight (Pakistan time).",
            429,
            headers,
        )
    return AppError(
        "too_many_requests",
        "Many people are using the checker right now. Please try again in a minute.",
        429,
        headers,
    )


# --- building blocks ---


def build_providers(settings: Settings) -> list[Provider]:
    """The provider chain in order. A provider without a key is left out.

    The adapters import their SDKs only when called, so building the list
    costs nothing.
    """
    from app.services.providers.claude import ClaudeProvider
    from app.services.providers.gemini import GeminiProvider

    providers: list[Provider] = []
    if settings.GEMINI_API_KEY is not None:
        providers.append(
            GeminiProvider(
                settings.GEMINI_API_KEY.get_secret_value(),
                settings.GEMINI_MODEL,
                settings.MAX_OUTPUT_TOKENS,
            )
        )
    if settings.ANTHROPIC_API_KEY is not None:
        providers.append(
            ClaudeProvider(
                settings.ANTHROPIC_API_KEY.get_secret_value(),
                settings.CLAUDE_MODEL,
                settings.MAX_OUTPUT_TOKENS,
            )
        )
    return providers


def strip_code_fence(text: str) -> str:
    """Remove a ```json ... ``` wrapper if a model added one.

    Example: '```json\\n{"a": 1}\\n```' -> '{"a": 1}'
    """
    text = text.strip()
    if text.startswith("```"):
        first_line_end = text.find("\n")
        text = text[first_line_end + 1 :] if first_line_end != -1 else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    return text.strip()


# Every field name our schema has. A path part not in this set is shown as "?",
# so nothing the AI invented can reach the log, even by a route we didn't foresee.
SCHEMA_FIELD_NAMES = frozenset(
    name
    for model in (ExtractionResult, BillRecord, MeterRow, UsageMonth, ChargeRow)
    for name in model.model_fields
)
MAX_LOGGED_ERRORS = 5  # a badly broken reply can have dozens; the first few are enough


def describe_validation_error(error: ValidationError) -> str:
    """Which fields failed, and how: safe to log, because it holds no values.

    Uses only Pydantic's location (field names and list positions) and its
    fixed error type. Never the message or the input: those repeat bill values.
    An unknown extra field is logged only as "extra_forbidden", without its
    name: the name itself could be personal (e.g. "Ali Khan").

    Examples:
        bill_month "September" -> "fields=bill.bill_month:string_pattern_mismatch"
        extra key "name"       -> "fields=extra_forbidden"
        7 problems             -> "fields=<first 5>,+2_more"
    """
    parts = []
    for item in error.errors(include_url=False, include_context=False, include_input=False):
        if item["type"] == "extra_forbidden":
            parts.append("extra_forbidden")
            continue
        path = ".".join(
            str(part) if isinstance(part, int) or part in SCHEMA_FIELD_NAMES else "?"
            for part in item["loc"]
        )
        parts.append(f"{path}:{item['type']}")
    shown = parts[:MAX_LOGGED_ERRORS]
    if len(parts) > MAX_LOGGED_ERRORS:
        shown.append(f"+{len(parts) - MAX_LOGGED_ERRORS}_more")
    return "fields=" + ",".join(shown)


def parse_reply(text: str) -> ExtractionResult:
    """Check the AI's text against our schema. Raise ProviderFailure if it fails.

    - previous_reading_date is dropped: the user types it, the AI never fills it.
    - Not a KE bill -> bill is null, whatever the AI sent.
    - A KE bill without its figures is not a usable answer.
    A schema failure is described by field path and error type only
    (describe_validation_error): a Pydantic message would repeat bill values.
    """
    try:
        raw = json.loads(strip_code_fence(text))
    except json.JSONDecodeError:
        raise ProviderFailure("invalid_output", "error=JSONDecodeError") from None
    if not isinstance(raw, dict):
        raise ProviderFailure("invalid_output", "error=not_an_object")
    bill = raw.get("bill")
    if isinstance(bill, dict):
        for field in USER_TYPED_FIELDS:
            bill.pop(field, None)
    try:
        result = ExtractionResult.model_validate(raw)
    except ValidationError as error:
        raise ProviderFailure(
            "invalid_output", f"error=ValidationError {describe_validation_error(error)}"
        ) from None

    if result.document_type != DocumentType.KE_BILL:
        return result.model_copy(update={"bill": None})
    if result.bill is None:
        raise ProviderFailure("invalid_output", "error=ke_bill_without_bill")
    return result


def log_call(provider: Provider, attempt: int, outcome: Outcome, latency_ms: int,
             usage: Usage, cost: float | None, detail: str, key_problem: bool) -> None:
    """One line per try. Only technical facts: never bill data, keys or error text."""
    line = (
        f"extraction_call provider={provider.name} model={provider.model} attempt={attempt} "
        f"outcome={outcome} latency_ms={latency_ms} input_tokens={usage.input_tokens} "
        f"output_tokens={usage.output_tokens} cost_usd={cost}"
    )
    if detail:
        line += f" {detail}"
    if key_problem:
        line += " key_problem=yes"
    if outcome == "ok":
        logger.info(line)
    elif outcome in RETRY_OUTCOMES:
        logger.warning(line)
    else:
        logger.error(line)


# --- the chain ---


async def extract(
    data: bytes,
    file_type: str,
    providers: list[Provider],
    store: LogStore,
    settings: Settings,
    *,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    now: Callable[[], datetime] = utc_now,
) -> Extraction:
    """Read the bill with the first provider that succeeds. Raises AppError otherwise.

    Example: extract(png_bytes, "png", [gemini, claude], store, settings)
      -> Extraction(result=ExtractionResult(document_type="ke_bill", bill=...), read_by="gemini")
    """
    usable = []
    for provider in providers:
        if has_price(provider.model, now()):
            usable.append(provider)
        else:
            # Its cost could not be counted toward the cap, so it is never called.
            logger.error(f"extraction_skip provider={provider.name} model={provider.model} "
                         "reason=no_price")
    if not usable:
        raise extraction_unavailable()

    deadline = clock() + settings.EXTRACT_TOTAL_TIMEOUT_S
    first_reservation = True

    for provider in usable:
        for attempt in range(1, TRIES_PER_PROVIDER + 1):
            time_left = deadline - clock()
            if time_left < settings.EXTRACT_MIN_TRY_S:
                logger.warning(f"extraction_stop reason=time_budget time_left_s={time_left:.1f}")
                raise extraction_unavailable()
            try_timeout = min(settings.EXTRACT_TRY_TIMEOUT_S, time_left)

            # Reserve first: this is where the cap and per-minute limit are checked.
            try:
                row_id = await asyncio.to_thread(store.reserve, provider.name, provider.model)
            except LimitReached as limit:
                logger.warning(f"extraction_stop reason={limit.kind}")
                if first_reservation:
                    raise limit_error(limit) from None
                raise extraction_unavailable() from None
            except Exception as exc:
                # LogStoreUnavailable, or any other database trouble: without the
                # log we cannot check the cap, so no AI call.
                name = "LogStoreUnavailable" if isinstance(exc, LogStoreUnavailable) else type(exc).__name__
                logger.error(f"extraction_stop reason=log_unavailable error={name}")
                raise database_unavailable() from None
            first_reservation = False

            started = clock()
            usage, result, failure = UNKNOWN_USAGE, None, None
            try:
                async with asyncio.timeout(try_timeout):
                    reply = await provider.call(data, file_type, try_timeout)
                usage = reply.usage
                result = parse_reply(reply.text)
            except TimeoutError:
                failure = ProviderFailure("timeout", "error=deadline")
            except ProviderFailure as caught:
                failure = caught
                if caught.usage is not None:
                    usage = caught.usage
            except Exception as exc:
                # A bug of ours or an unexpected library error: log its class only.
                failure = ProviderFailure("provider_error", f"error={type(exc).__name__}")

            outcome: Outcome = "ok" if failure is None else failure.outcome
            latency_ms = round((clock() - started) * 1000)
            cost = cost_usd(provider.model, usage.input_tokens, usage.output_tokens, now())
            log_call(provider, attempt, outcome, latency_ms, usage, cost,
                     failure.detail if failure else "", bool(failure and failure.key_problem))
            try:
                await asyncio.to_thread(
                    store.finish,
                    row_id,
                    outcome=outcome,
                    latency_ms=latency_ms,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    cost_usd=cost,
                )
            except Exception as exc:
                # The reading (if any) is still good; the row stays "started".
                logger.error(f"request_log_finish_failed row_id={row_id} "
                             f"error={type(exc).__name__}")

            if failure is None:
                return Extraction(result=result, read_by=provider.name)
            if outcome not in RETRY_OUTCOMES:
                break  # no retry: next provider
            if attempt < TRIES_PER_PROVIDER and outcome in BACKOFF_OUTCOMES:
                if deadline - clock() - RETRY_BACKOFF_S >= settings.EXTRACT_MIN_TRY_S:
                    await sleep(RETRY_BACKOFF_S)

    raise extraction_unavailable()
