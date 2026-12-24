"""Checks the deployment settings files, so a typo cannot slip through unnoticed.

Vercel reads these when it builds; a mistake would only show up after a deploy.
"""
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def read_vercel_config() -> dict:
    return json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))


def test_python_version_is_3_12():
    # Vercel supports 3.12-3.14; 3.12 matches Docker and CI.
    assert (REPO_ROOT / ".python-version").read_text().strip() == "3.12"


def test_function_runs_in_singapore_next_to_neon():
    assert read_vercel_config()["regions"] == ["sin1"]


def test_settings_point_at_the_real_entry_file():
    # The key must be the file Vercel finds the FastAPI app in, or the
    # exclusions below silently apply to nothing.
    entry_files = list(read_vercel_config()["functions"])

    assert entry_files == ["app/main.py"]
    assert (REPO_ROOT / "app" / "main.py").is_file()


def test_tests_golden_set_and_migrations_stay_out_of_the_function():
    excluded = read_vercel_config()["functions"]["app/main.py"]["excludeFiles"]

    for folder in ("tests/**", "eval/**", "tools/**", "migrations/**"):
        assert folder in excluded
    # The page template must stay in: it is not excluded.
    assert "app/" not in excluded
