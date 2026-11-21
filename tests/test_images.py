"""Running the generator on 2 cases makes 2 PNGs of the right size.

Fails with NotImplementedError until format_amount and draw_table are written.
"""
import json
from pathlib import Path

from PIL import Image

from tools.make_bill_images import HEIGHT, WIDTH, render_case

GOLDEN = Path(__file__).resolve().parent.parent / "eval" / "golden_set_v1.json"


def test_two_cases_make_two_pngs(tmp_path):
    cases = {c["id"]: c for c in json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]}
    for case_id in ["dev-01", "dev-13"]:  # one KE bill, one shop receipt
        render_case(cases[case_id], tmp_path)

    pngs = sorted(p.name for p in tmp_path.glob("*.png"))
    assert pngs == ["dev-01.png", "dev-13.png"]
    for name in pngs:
        with Image.open(tmp_path / name) as img:
            assert img.size == (WIDTH, HEIGHT) == (1240, 1754)
