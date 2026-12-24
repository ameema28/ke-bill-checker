"""Types shared by the provider adapters and the extraction chain.

No SDK is imported here, so the chain and its tests never need one.
"""
from dataclasses import dataclass
from typing import Literal, Protocol

# What happened on one try. "started" is written when a call is reserved and
# replaced by the real outcome when it ends (ADR-018, reserve before calling).
Outcome = Literal[
    "started",
    "ok",
    "timeout",
    "rate_limited",
    "provider_error",
    "invalid_output",
    "bad_request",
    "auth_error",
    "blocked",
]

# Worth one more try on the same provider: the next answer may well differ.
RETRY_OUTCOMES = frozenset({"timeout", "rate_limited", "provider_error", "invalid_output"})
# The provider is busy or broken: wait a moment before that one retry.
BACKOFF_OUTCOMES = frozenset({"rate_limited", "provider_error"})

# File type from our upload check -> the MIME type the AI services expect.
MIME_TYPES = {"jpeg": "image/jpeg", "png": "image/png", "pdf": "application/pdf"}


@dataclass(frozen=True)
class Usage:
    """Tokens one call used. None means unknown, never a guess."""

    input_tokens: int | None = None
    output_tokens: int | None = None  # thinking tokens included


UNKNOWN_USAGE = Usage()


@dataclass(frozen=True)
class ProviderReply:
    """A reply that came back in full: the text (should be JSON) and its usage."""

    text: str
    usage: Usage


class ProviderFailure(Exception):
    """One try failed. Carries only safe facts that may be logged.

    `detail` is a short label such as "status=429", "finish=MAX_TOKENS" or
    "error=ValidationError". It never holds an error message: those can repeat
    bill values or request details.
    """

    def __init__(
        self,
        outcome: Outcome,
        detail: str = "",
        usage: Usage | None = None,
        key_problem: bool = False,
    ):
        super().__init__(f"{outcome} {detail}".strip())
        self.outcome = outcome
        self.detail = detail
        self.usage = usage  # None = not known at this point (the chain may know it)
        self.key_problem = key_problem


class Provider(Protocol):
    """What the extraction chain needs from an AI service adapter."""

    name: str  # "gemini" or "claude"; also the "read_by" value in the reply
    model: str

    async def call(self, data: bytes, file_type: str, timeout_s: float) -> ProviderReply:
        """Send the document once. Raise ProviderFailure on any failure."""
        ...


def outcome_for_status(status: int | None) -> Outcome:
    """Map an HTTP status code from a provider to our outcome.

    Examples: 429 -> "rate_limited", 401 -> "auth_error", 404 -> "bad_request",
    503 -> "provider_error", 408 -> "timeout".
    """
    if status == 408:
        return "timeout"
    if status == 429:
        return "rate_limited"
    if status in (401, 402, 403):  # wrong key, unpaid account, no permission
        return "auth_error"
    if status is not None and 400 <= status < 500:
        return "bad_request"
    return "provider_error"  # 5xx, or no usable status at all
