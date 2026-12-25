"""Cold start: heavy packages load only when they are really needed (ADR-018).

Each check runs in a fresh Python process, so imports made by other tests
don't count.
"""
import subprocess
import sys

import pytest

HEAVY = ("google.genai", "anthropic", "pypdf", "sqlalchemy", "psycopg")


@pytest.mark.parametrize(
    "module",
    ["app.main", "app.services.extraction", "app.services.upload", "app.services.usage_log",
     "app.services.providers.gemini", "app.services.providers.claude"],
)
def test_importing_does_not_load_sdks_pypdf_or_the_database(module):
    check = f"import sys, {module}; print([m for m in {HEAVY!r} if m in sys.modules])"

    result = subprocess.run(
        [sys.executable, "-c", check], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "[]"
