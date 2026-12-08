"""The golden set is FROZEN: its SHA-256 must match the saved fingerprint."""
import hashlib
from pathlib import Path

EVAL = Path(__file__).resolve().parent.parent / "eval"


def test_golden_set_hash_matches_frozen_file():
    actual = hashlib.sha256((EVAL / "golden_set_v1.json").read_bytes()).hexdigest()
    expected = (EVAL / "FROZEN.sha256").read_text().strip()
    assert actual == expected, "golden_set_v1.json changed! Fixes go into a v2 file, never into v1."
