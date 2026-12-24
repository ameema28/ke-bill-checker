"""Unit tests for the F2 settings, the .env example and AppError headers."""
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import AppError, register_error_handlers

REPO_ROOT = Path(__file__).resolve().parents[2]
FAKE_KEY = "TEST-KEY-SECRET-123"


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    # Settings reads the environment; a key set on this machine must not leak
    # into the tests.
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def test_extraction_defaults_match_adr_018():
    settings = Settings()

    assert settings.GEMINI_MODEL == "gemini-3.8-flash"
    assert settings.CLAUDE_MODEL == "claude-haiku-5-5"
    assert settings.EXTRACT_TRY_TIMEOUT_S == 20
    assert settings.EXTRACT_TOTAL_TIMEOUT_S == 60
    assert settings.EXTRACT_MIN_TRY_S == 10
    assert settings.MAX_OUTPUT_TOKENS == 8000
    assert settings.DAILY_COST_CAP_USD == 0.50
    assert settings.MAX_CALLS_PER_MINUTE == 10
    assert settings.MAX_PDF_PAGES == 3
    assert settings.GEMINI_API_KEY is None
    assert settings.ANTHROPIC_API_KEY is None


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_key_counts_as_no_key(monkeypatch, blank):
    monkeypatch.setenv("GEMINI_API_KEY", blank)

    assert Settings().GEMINI_API_KEY is None


def test_key_is_hidden_when_settings_are_printed(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    settings = Settings()

    assert FAKE_KEY not in repr(settings)
    assert FAKE_KEY not in str(settings.GEMINI_API_KEY)
    # The real value is only available when asked for explicitly.
    assert settings.GEMINI_API_KEY.get_secret_value() == FAKE_KEY


def test_env_example_leaves_ai_keys_empty():
    # A placeholder such as "your-key-here" would be taken for a real key.
    lines = (REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    values = dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))

    assert values["GEMINI_API_KEY"] == ""
    assert values["ANTHROPIC_API_KEY"] == ""


def test_app_error_headers_reach_the_reply():
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/limited")
    def limited():
        raise AppError("too_many_requests", "Busy.", 429, headers={"Retry-After": "30"})

    response = TestClient(app).get("/limited")

    assert response.status_code == 429
    assert response.headers["retry-after"] == "30"
    assert response.json() == {"error": {"code": "too_many_requests", "message": "Busy."}}
