"""Claude adapter: one call through the anthropic SDK (ADR-018).

Our schema has 34 nullable fields; Claude's structured output allows 16 for
models 5.5 and earlier (claude-haiku-5-5 included). So the schema goes in the
prompt and our Pydantic check is the lock, exactly as for Gemini.
The SDK is imported inside the functions only (cold start).
Checked against the installed anthropic 2.25.0.
"""
import base64

from app.services import prompt
from app.services.providers.base import (
    MIME_TYPES,
    ProviderFailure,
    ProviderReply,
    Usage,
    outcome_for_status,
)

SDK_TIMEOUT_MARGIN_S = 2  # our asyncio deadline fires first
CUT_OFF_STOP_REASONS = frozenset({"max_tokens", "model_context_window_exceeded"})


def document_block(data: bytes, file_type: str) -> dict:
    """The document part of the message: "document" for a PDF, "image" for a photo."""
    source = {
        "type": "base64",
        "media_type": MIME_TYPES[file_type],
        "data": base64.standard_b64encode(data).decode("ascii"),
    }
    block_type = "document" if file_type == "pdf" else "image"
    return {"type": block_type, "source": source}


def build_request(model: str, data: bytes, file_type: str, max_output_tokens: int) -> dict:
    """Arguments for messages.create."""
    return {
        "model": model,
        "max_tokens": max_output_tokens,
        "system": prompt.claude_system_prompt(),
        "messages": [
            {
                "role": "user",
                "content": [
                    document_block(data, file_type),
                    {"type": "text", "text": prompt.USER_MESSAGE},
                ],
            }
        ],
    }


def usage_from(usage) -> Usage:
    """Input = fresh + cache-write + cache-read tokens (we use no caching, so 0)."""
    if usage is None:
        return Usage()
    input_tokens = usage.input_tokens
    if input_tokens is not None:
        input_tokens += (usage.cache_creation_input_tokens or 0) + (
            usage.cache_read_input_tokens or 0
        )
    return Usage(input_tokens=input_tokens, output_tokens=usage.output_tokens)


def reply_from_message(message) -> ProviderReply:
    """Accept a full reply, or raise ProviderFailure for refused, cut-off or empty ones."""
    usage = usage_from(message.usage)
    if message.stop_reason == "refusal":
        raise ProviderFailure("blocked", "stop=refusal", usage)
    if message.stop_reason in CUT_OFF_STOP_REASONS:
        raise ProviderFailure("invalid_output", f"stop={message.stop_reason}", usage)
    text = "".join(
        block.text for block in message.content or [] if getattr(block, "type", "") == "text"
    )
    if not text.strip():
        raise ProviderFailure("invalid_output", "empty_reply", usage)
    return ProviderReply(text=text, usage=usage)


def classify_error(exc: Exception) -> ProviderFailure:
    """Turn any exception from the SDK into our outcome (table in ADR-018)."""
    import anthropic

    # Order matters: APITimeoutError is a subclass of APIConnectionError.
    if isinstance(exc, anthropic.APITimeoutError):
        return ProviderFailure("timeout", "error=APITimeoutError")
    if isinstance(exc, anthropic.APIConnectionError):
        return ProviderFailure("provider_error", "error=APIConnectionError")
    if isinstance(exc, anthropic.APIStatusError):
        status = exc.status_code
        return ProviderFailure(
            outcome_for_status(status), f"status={status}", key_problem=status == 401
        )
    return ProviderFailure("provider_error", f"error={type(exc).__name__}")


class ClaudeProvider:
    name = "claude"

    def __init__(self, api_key: str, model: str, max_output_tokens: int):
        self._api_key = api_key  # never logged
        self.model = model
        self.max_output_tokens = max_output_tokens

    def make_client(self, timeout_s: float):
        import anthropic

        # max_retries=0: the SDK retries twice by default (3 billed calls).
        # We retry ourselves, so every call is logged and counted.
        return anthropic.AsyncAnthropic(
            api_key=self._api_key, max_retries=0, timeout=timeout_s + SDK_TIMEOUT_MARGIN_S
        )

    async def call(self, data: bytes, file_type: str, timeout_s: float) -> ProviderReply:
        request = build_request(self.model, data, file_type, self.max_output_tokens)
        async with self.make_client(timeout_s) as client:
            try:
                message = await client.messages.create(**request)
            except Exception as exc:
                raise classify_error(exc) from None
        return reply_from_message(message)
