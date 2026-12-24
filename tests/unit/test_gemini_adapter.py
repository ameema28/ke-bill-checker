"""Unit tests for the Gemini adapter. No network: SDK objects are built by hand
and the client is replaced by a fake. AC5, AC9, ADR-018.
"""
import asyncio

import pytest

genai = pytest.importorskip("google.genai")  # skips where Windows blocks the SDK
import httpx2  # noqa: E402
from google.genai import errors, types  # noqa: E402

from app.services import prompt  # noqa: E402
from app.services.providers import gemini  # noqa: E402
from app.services.providers.base import ProviderFailure  # noqa: E402

FAKE_KEY = "TEST-KEY-SECRET-123"


def make_response(text='{"document_type": "not_a_bill"}', finish="STOP", block=None,
                  prompt_tokens=1200, answer_tokens=300, thinking_tokens=500):
    candidates = []
    if finish is not None:
        candidates = [
            types.Candidate(
                content=types.Content(role="model", parts=[types.Part(text=text)] if text else []),
                finish_reason=finish,
            )
        ]
    return types.GenerateContentResponse(
        candidates=candidates,
        prompt_feedback=(
            types.GenerateContentResponsePromptFeedback(block_reason=block) if block else None
        ),
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=prompt_tokens,
            candidates_token_count=answer_tokens,
            thoughts_token_count=thinking_tokens,
        ),
    )


# --- request settings ---


def test_config_asks_for_json_with_our_schema_and_limits():
    config = gemini.build_config(max_output_tokens=8000, timeout_s=20)

    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == prompt.wire_schema()
    assert config.max_output_tokens == 8000
    assert config.thinking_config.thinking_level == types.ThinkingLevel.LOW
    assert config.system_instruction == prompt.INSTRUCTIONS


def test_config_switches_off_automatic_continuation_and_storage():
    # Each continuation hop would be another billed request outside our log.
    config = gemini.build_config(max_output_tokens=8000, timeout_s=20)

    assert config.automatic_continuation is False
    assert config.store is False


def test_timeout_is_in_milliseconds_and_sdk_does_not_retry():
    options = gemini.build_http_options(20)

    assert options.timeout == 22_000  # 20 s + 2 s margin, in ms
    assert options.retry_options.attempts == 1


# --- replies ---


def test_output_tokens_include_thinking():
    reply = gemini.reply_from_response(make_response(answer_tokens=300, thinking_tokens=500))

    assert reply.usage.input_tokens == 1200
    assert reply.usage.output_tokens == 800


def test_unknown_token_counts_stay_unknown():
    response = make_response(prompt_tokens=None, answer_tokens=None, thinking_tokens=None)

    reply = gemini.reply_from_response(response)

    assert reply.usage.input_tokens is None
    assert reply.usage.output_tokens is None


def test_full_reply_is_accepted():
    reply = gemini.reply_from_response(make_response(text='{"a": 1}'))

    assert reply.text == '{"a": 1}'


@pytest.mark.parametrize(
    "response, outcome, detail",
    [
        (make_response(finish="MAX_TOKENS"), "invalid_output", "finish=MAX_TOKENS"),
        (make_response(finish="CONTINUATION"), "invalid_output", "finish=CONTINUATION"),
        (make_response(finish="SAFETY"), "blocked", "finish=SAFETY"),
        (make_response(finish="SPII"), "blocked", "finish=SPII"),
        (make_response(finish=None, block="SAFETY"), "blocked", "block_reason=SAFETY"),
        (make_response(finish=None), "invalid_output", "no_candidates"),
        (make_response(text=""), "invalid_output", "empty_reply"),
        (make_response(text="   "), "invalid_output", "empty_reply"),
    ],
    ids=["cut-off", "continuation", "safety", "spii", "prompt-blocked", "no-candidates",
         "no-text", "blank-text"],
)
def test_incomplete_replies_are_failures(response, outcome, detail):
    with pytest.raises(ProviderFailure) as caught:
        gemini.reply_from_response(response)

    assert caught.value.outcome == outcome
    assert caught.value.detail == detail
    # Tokens of a cut-off or blocked reply were still billed: keep them.
    assert caught.value.usage.input_tokens == 1200


# --- errors ---


def google_error(code, status="", message="", reason=None):
    body = {"error": {"code": code, "status": status, "message": message}}
    if reason:
        body["error"]["details"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                                     "reason": reason}]
    error_class = errors.ClientError if code < 500 else errors.ServerError
    return error_class(code, body)


@pytest.mark.parametrize(
    "exc, outcome",
    [
        (httpx2.ReadTimeout("timed out"), "timeout"),
        (httpx2.ConnectError("no route"), "provider_error"),
        (google_error(408, "DEADLINE_EXCEEDED"), "timeout"),
        (google_error(429, "RESOURCE_EXHAUSTED"), "rate_limited"),
        (google_error(500, "INTERNAL"), "provider_error"),
        (google_error(503, "UNAVAILABLE"), "provider_error"),
        (google_error(400, "INVALID_ARGUMENT", "Request contains an invalid argument."),
         "bad_request"),
        (google_error(401, "UNAUTHENTICATED"), "auth_error"),
        (google_error(403, "PERMISSION_DENIED"), "auth_error"),
        (google_error(404, "NOT_FOUND"), "bad_request"),
        (ValueError("something odd"), "provider_error"),
    ],
    ids=["read-timeout", "connect-error", "408", "429", "500", "503", "400", "401", "403",
         "404", "other"],
)
def test_error_mapping(exc, outcome):
    assert gemini.classify_error(exc).outcome == outcome


@pytest.mark.parametrize(
    "exc",
    [
        google_error(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key.",
                     reason="API_KEY_INVALID"),
        google_error(400, "INVALID_ARGUMENT", "API key not valid."),
        google_error(401, "UNAUTHENTICATED", "The API key is missing, invalid, or expired."),
    ],
    ids=["400-with-reason", "400-message-only", "401"],
)
def test_invalid_key_is_an_auth_error_marked_as_key_problem(exc):
    failure = gemini.classify_error(exc)

    assert failure.outcome == "auth_error"
    assert failure.key_problem is True
    # Only the status goes into the loggable detail, never the message.
    assert "API key" not in failure.detail


def test_other_400_is_not_a_key_problem():
    failure = gemini.classify_error(google_error(400, "INVALID_ARGUMENT", "Bad schema."))

    assert failure.key_problem is False


# --- the call itself, with a fake client ---


class FakeAsyncModels:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeClient:
    """Stands in for genai.Client; records how it was built and whether it was closed."""

    made = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.aio = self
        self.models = FakeAsyncModels(FakeClient.result)
        self.closed = False
        FakeClient.made.append(self)

    async def aclose(self):
        self.closed = True


@pytest.fixture
def fake_client(monkeypatch):
    FakeClient.made = []
    monkeypatch.setattr(genai, "Client", FakeClient)
    return FakeClient


def test_call_sends_document_and_closes_client(fake_client):
    fake_client.result = make_response(text='{"document_type": "not_a_bill"}')
    provider = gemini.GeminiProvider(FAKE_KEY, "gemini-3.8-flash", 8000)

    reply = asyncio.run(provider.call(b"\x89PNG fake", "png", timeout_s=20))

    client = fake_client.made[0]
    assert reply.text == '{"document_type": "not_a_bill"}'
    assert client.kwargs["enterprise"] is False
    assert client.kwargs["api_key"] == FAKE_KEY
    assert client.closed
    sent = client.models.calls[0]
    assert sent["model"] == "gemini-3.8-flash"
    assert sent["contents"][0].inline_data.mime_type == "image/png"
    assert sent["config"].automatic_continuation is False


def test_call_maps_errors_and_still_closes_client(fake_client):
    fake_client.result = google_error(429, "RESOURCE_EXHAUSTED")
    provider = gemini.GeminiProvider(FAKE_KEY, "gemini-3.8-flash", 8000)

    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(provider.call(b"%PDF-1.7 fake", "pdf", timeout_s=20))

    assert caught.value.outcome == "rate_limited"
    assert fake_client.made[0].closed
    assert FAKE_KEY not in str(caught.value)
