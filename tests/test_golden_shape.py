"""Shape of the golden set: 30 cases, 15 per split, unique ids, valid bills.

Reads the JSON directly (not via load_cases) so these checks don't depend on the image generator.
"""
import json
from collections import Counter
from pathlib import Path

import pytest

from app.schemas import BillRecord

GOLDEN = Path(__file__).resolve().parent.parent / "eval" / "golden_set_v1.json"
CASES = json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]


def test_has_30_cases():
    assert len(CASES) == 30


def test_15_dev_and_15_heldout():
    assert Counter(c["split"] for c in CASES) == {"dev": 15, "heldout": 15}


def test_ids_are_unique():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids))


# parametrize = one test per case, so a failure names the exact case id
@pytest.mark.parametrize("case", [c for c in CASES if c["bill"] is not None], ids=lambda c: c["id"])
def test_every_bill_passes_billrecord(case):
    BillRecord.model_validate(case["bill"])
