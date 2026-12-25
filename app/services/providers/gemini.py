"""Gemini adapter: one call through the native google-genai SDK (ADR-018).

The SDK is imported inside the functions, never at the top of this file, so
the app's cold start (pages, /health) does not pay for loading it.
Checked against the installed google-genai 3.12.0.
"""
from app.services import prompt
from app.services.providers.base import (
    MIME_TYPES,
    ProviderFailure,
    ProviderReply,
    Usage,
    outcome_for_status,
)

# Our own asyncio deadline should fire first; the SDK's timeout is a backup.
SDK_TIMEOUT_MARGIN_S = 2

# Finish reasons that mean the model refused or was stopped for safety.
BLOCKED_FINISH_REASONS = frozenset(
    {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"}
)
# Finish reasons that mean the reply was cut off before the end.
CUT_OFF_FINISH_REASONS = frozenset({"MAX_TOKENS", "CONTINUATION"})


def build_http_options(timeout_s: float):
    """Timeout (in MILLISECONDS for this SDK) and no SDK retries.

    We retry ourselves, so every billed call goes through our log.
    Example: build_http_options(20).timeout -> 22000
    """
    from google.genai import types

    return types.HttpOptions(
        timeout=int((timeout_s + SDK_TIMEOUT_MARGIN_S) * 1000),
        retry_options=types.HttpRetryOptions(attempts=1),
    )


def build_config(max_output_tokens: int, timeout_s: float):
    """Settings for one generate_content call."""
    from google.genai import types

    return types.GenerateContentConfig(
        system_instruction=prompt.INSTRUCTIONS,
        # JSON that follows our schema. (3.12.0 refuses "response_format".)
        response_mime_type="application/json",
        response_json_schema=prompt.wire_schema(),
        # Thinking included, so one call has a known maximum cost.
        max_output_tokens=max_output_tokens,
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        # On by default: the SDK would quietly send more billed requests when
        # a reply ends with CONTINUATION. One try = one request.
        automatic_continuation=False,
        # Ask Google not to keep this request in its logs.
        store=False,
        http_options=build_http_options(timeout_s),
    )


def usage_from(metadata) -> Usage:
    """Token counts from the reply. Output = answer + thinking (both are billed)."""
    if metadata is None:
        return Usage()
    answer = metadata.candidates_token_count
    thinking = metadata.thoughts_token_count
    output = None if answer is None and thinking is None else (answer or 0) + (thinking or 0)
    return Usage(input_tokens=metadata.prompt_token_count, output_tokens=output)


def _name(value) -> str:
    """Enum or text -> plain text, e.g. FinishReason.MAX_TOKENS -> "MAX_TOKENS"."""
    return getattr(value, "value", None) or str(value)


def reply_from_response(response) -> ProviderReply:
    """Accept a full reply, or raise ProviderFailure for blocked, cut-off or empty ones."""
    usage = usage_from(response.usage_metadata)

    feedback = response.prompt_feedback
    if feedback is not None and feedback.block_reason is not None:
        raise ProviderFailure("blocked", f"block_reason={_name(feedback.block_reason)}", usage)

    if not response.candidates:
        raise ProviderFailure("invalid_output", "no_candidates", usage)

    finish = response.candidates[0].finish_reason
    finish_name = _name(finish) if finish is not None else ""
    if finish_name in BLOCKED_FINISH_REASONS:
        raise ProviderFailure("blocked", f"finish={finish_name}", usage)
    if finish_name in CUT_OFF_FINISH_REASONS:
        raise ProviderFailure("invalid_output", f"finish={finish_name}", usage)

    text = response.text
    if not text or not text.strip():
        raise ProviderFailure("invalid_output", "empty_reply", usage)
    return ProviderReply(text=text, usage=usage)


def names_the_api_key(details) -> bool:
    """True if a Google error body says the problem is the API key.

    Google's docs disagree on whether a bad key gives 401 or 400, so a 400 is
    checked too. Looks at machine-readable parts first (reason, status), then
    the message. Only True/False is logged, never the text itself.
    Example body: {"error": {"code": 400, "status": "INVALID_ARGUMENT",
      "message": "API key not valid...", "details": [{"reason": "API_KEY_INVALID"}]}}
    """
    if not isinstance(details, dict):
        return False
    error = details.get("error", details)
    if not isinstance(error, dict):
        return False
    for item in error.get("details") or []:
        if isinstance(item, dict) and "API_KEY" in str(item.get("reason", "")).upper():
            return True
    if str(error.get("status", "")).upper() == "UNAUTHENTICATED":
        return True
    return "api key" in str(error.get("message", "")).lower()


def classify_error(exc: Exception) -> ProviderFailure:
    """Turn any exception from the SDK into our outcome (table in ADR-018)."""
    import httpx2
    from google.genai import errors

    # Order matters: a timeout is also a kind of transport error.
    if isinstance(exc, httpx2.TimeoutException):
        return ProviderFailure("timeout", f"error={type(exc).__name__}")
    if isinstance(exc, httpx2.TransportError):
        return ProviderFailure("provider_error", f"error={type(exc).__name__}")
    if isinstance(exc, errors.APIError):
        status = exc.code if isinstance(exc.code, int) else None
        outcome = outcome_for_status(status)
        key_problem = status == 401 or (status == 400 and names_the_api_key(exc.details))
        if key_problem:
            outcome = "auth_error"
        return ProviderFailure(outcome, f"status={status}", key_problem=key_problem)
    return ProviderFailure("provider_error", f"error={type(exc).__name__}")


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str, max_output_tokens: int):
        self._api_key = api_key  # never logged
        self.model = model
        self.max_output_tokens = max_output_tokens

    async def call(self, data: bytes, file_type: str, timeout_s: float) -> ProviderReply:
        from google import genai
        from google.genai import types

        # enterprise=False and an explicit key: environment variables cannot
        # switch this client to another backend or another key.
        # A new client per call: an async client must not outlive its event loop.
        client = genai.Client(
            enterprise=False, api_key=self._api_key, http_options=build_http_options(timeout_s)
        ).aio
        try:
            response = await client.models.generate_content(
                model=self.model,
                contents=[
                    types.Part.from_bytes(data=data, mime_type=MIME_TYPES[file_type]),
                    prompt.USER_MESSAGE,
                ],
                config=build_config(self.max_output_tokens, timeout_s),
            )
        except Exception as exc:
            # "from None": the SDK's error text is not carried along.
            raise classify_error(exc) from None
        finally:
            await client.aclose()
        return reply_from_response(response)
