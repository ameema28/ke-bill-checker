"""Unit tests for the Claude adapter. No network: SDK errors are built by hand
and the client is replaced by a fake. AC5, ADR-018.
"""
import asyncio
import base64
from types import SimpleNamespace

import pytest

anthropic = pytest.importorskip("anthropic")  # skips where Windows blocks the SDK
import httpx2  # noqa: E402

from app.services import prompt  # noqa: E402
from app.services.providers import claude  # noqa: E402
from app.services.providers.base import ProviderFailure  # noqa: E402

FAKE_KEY = "TEST-KEY-SECRET-123"
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(error_class, code):
    return error_class("failed", response=httpx2.Response(code, request=REQUEST), body=None)


def make_message(text='{"document_type": "not_a_bill"}', stop_reason="end_turn",
                 input_tokens=900, output_tokens=400):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)] if text is not None else [],
        stop_reason=stop_reason,
        usage=SimpleNamespace(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_creation_input_tokens=None,
            cache_read_input_tokens=None,
        ),
    )


# --- request ---


def test_client_has_no_sdk_retries():
    # The SDK's default is 2 retries: 3 billed calls for one try of ours.
    client = claude.ClaudeProvider(FAKE_KEY, "claude-haiku-5-5", 8000).make_client(20)

    assert client.max_retries == 0
    assert client.timeout == 22  # seconds: 20 + 2 margin


def test_pdf_goes_as_a_document_block():
    block = claude.document_block(b"%PDF-1.7 fake", "pdf")

    assert block["type"] == "document"
    assert block["source"]["media_type"] == "application/pdf"
    assert base64.standard_b64decode(block["source"]["data"]) == b"%PDF-1.7 fake"


@pytest.mark.parametrize("file_type, media_type", [("png", "image/png"), ("jpeg", "image/jpeg")])
def test_photo_goes_as_an_image_block(file_type, media_type):
    block = claude.document_block(b"fake", file_type)

    assert block["type"] == "image"
    assert block["source"]["media_type"] == media_type


def test_request_carries_schema_in_the_system_prompt():
    request = claude.build_request("claude-haiku-5-5", b"fake", "png", 8000)

    assert request["model"] == "claude-haiku-5-5"
    assert request["max_tokens"] == 8000
    assert request["system"] == prompt.claude_system_prompt()
    # No native structured output: our schema has too many nullable fields.
    assert "output_format" not in request and "output_config" not in request


# --- replies ---


def test_full_reply_is_accepted_with_usage():
    reply = claude.reply_from_message(make_message())

    assert reply.text == '{"document_type": "not_a_bill"}'
    assert reply.usage.input_tokens == 900
    assert reply.usage.output_tokens == 400


@pytest.mark.parametrize(
    "message, outcome",
    [
        (make_message(stop_reason="refusal"), "blocked"),
        (make_message(stop_reason="max_tokens"), "invalid_output"),
        (make_message(stop_reason="model_context_window_exceeded"), "invalid_output"),
        (make_message(text=None), "invalid_output"),
        (make_message(text="  "), "invalid_output"),
    ],
    ids=["refusal", "cut-off", "context-full", "no-text", "blank-text"],
)
def test_incomplete_replies_are_failures(message, outcome):
    with pytest.raises(ProviderFailure) as caught:
        claude.reply_from_message(message)

    assert caught.value.outcome == outcome
    assert caught.value.usage.input_tokens == 900  # billed tokens are kept


# --- errors ---


@pytest.mark.parametrize(
    "exc, outcome",
    [
        (anthropic.APITimeoutError(request=REQUEST), "timeout"),
        (anthropic.APIConnectionError(request=REQUEST), "provider_error"),
        (status_error(anthropic.RequestTimeoutError, 408), "timeout"),
        (status_error(anthropic.RateLimitError, 429), "rate_limited"),
        (status_error(anthropic.InternalServerError, 500), "provider_error"),
        (status_error(anthropic.ServiceUnavailableError, 503), "provider_error"),
        (status_error(anthropic.OverloadedError, 529), "provider_error"),
        (status_error(anthropic.BadRequestError, 400), "bad_request"),
        (status_error(anthropic.AuthenticationError, 401), "auth_error"),
        (status_error(anthropic.PaymentRequiredError, 402), "auth_error"),
        (status_error(anthropic.PermissionDeniedError, 403), "auth_error"),
        (status_error(anthropic.NotFoundError, 404), "bad_request"),
        (ValueError("something odd"), "provider_error"),
    ],
    ids=["timeout", "connection", "408", "429", "500", "503", "529", "400", "401", "402",
         "403", "404", "other"],
)
def test_error_mapping(exc, outcome):
    assert claude.classify_error(exc).outcome == outcome


def test_timeout_is_not_mistaken_for_a_connection_error():
    # APITimeoutError is a subclass of APIConnectionError; order matters.
    assert isinstance(anthropic.APITimeoutError(request=REQUEST), anthropic.APIConnectionError)
    assert claude.classify_error(anthropic.APITimeoutError(request=REQUEST)).outcome == "timeout"


def test_401_is_marked_as_key_problem():
    assert claude.classify_error(status_error(anthropic.AuthenticationError, 401)).key_problem


# --- the call itself, with a fake client ---


class FakeMessages:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeClient:
    def __init__(self, result):
        self.messages = FakeMessages(result)
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        self.closed = True


def test_call_sends_request_and_closes_client(monkeypatch):
    provider = claude.ClaudeProvider(FAKE_KEY, "claude-haiku-5-5", 8000)
    fake = FakeClient(make_message())
    monkeypatch.setattr(provider, "make_client", lambda timeout_s: fake)

    reply = asyncio.run(provider.call(b"%PDF-1.7 fake", "pdf", timeout_s=20))

    assert reply.text == '{"document_type": "not_a_bill"}'
    assert fake.messages.calls[0]["messages"][0]["content"][0]["type"] == "document"
    assert fake.closed


def test_call_maps_errors_and_still_closes_client(monkeypatch):
    provider = claude.ClaudeProvider(FAKE_KEY, "claude-haiku-5-5", 8000)
    fake = FakeClient(status_error(anthropic.OverloadedError, 529))
    monkeypatch.setattr(provider, "make_client", lambda timeout_s: fake)

    with pytest.raises(ProviderFailure) as caught:
        asyncio.run(provider.call(b"fake", "png", timeout_s=20))

    assert caught.value.outcome == "provider_error"
    assert fake.closed
