"""Tests for the bill-image helpers in tools/make_bill_images.py:
format_amount, draw_table and load_cases.
"""
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from tools.make_bill_images import ROW_HEIGHT, draw_table, format_amount, load_cases

GOLDEN = Path(__file__).resolve().parent.parent / "eval" / "golden_set_v1.json"


# ---------------------------------------------------------------- format_amount
@pytest.mark.parametrize("value, expected", [
    (1054, "1,054.00"),
    (1054.0, "1,054.00"),
    (12020.24, "12,020.24"),
    (1234567.5, "1,234,567.50"),
    (-47.25, "-47.25"),
    (-1202.5, "-1,202.50"),
    (0, "0.00"),
    (None, ""),
])
def test_format_amount(value, expected):
    assert format_amount(value) == expected


# ---------------------------------------------------------------- draw_table
def _blank():
    img = Image.new("RGB", (600, 400), "white")
    return img, ImageDraw.Draw(img)


def test_draw_table_returns_y_after_rows():
    _, d = _blank()
    y = draw_table(d, (50, 100), ["A", "B"], [["1", "2"], ["3", "4"]], [100, 200])
    assert y == 100 + ROW_HEIGHT * 3


def test_draw_table_header_only():
    _, d = _blank()
    assert draw_table(d, (50, 100), ["A", "B"], [], [100, 200]) == 100 + ROW_HEIGHT


def test_draw_table_draws_inside_its_box_only():
    img, d = _blank()
    y = draw_table(d, (50, 100), ["A", "B"], [["1", "2"]], [100, 200])
    # something was drawn inside the table area
    # (getextrema gives (min, max) per colour channel; all-white = ((255, 255),) * 3)
    assert img.crop((50, 100, 351, y + 1)).getextrema() != ((255, 255),) * 3
    # nothing drawn below the returned y (allow 1px for the bottom border line)
    below = img.crop((0, y + 2, 600, 400))
    assert below.getextrema() == ((255, 255),) * 3
    # nothing drawn right of the table width (50 + 100 + 200 = 350, +1px border)
    right = img.crop((352, 0, 600, 400))
    assert right.getextrema() == ((255, 255),) * 3


def test_draw_table_draws_black_cell_borders():
    img, d = _blank()
    y = draw_table(d, (50, 100), ["A", "B"], [["1", "2"]], [100, 200])
    # corners of the table and the line between the two columns / the two rows
    assert img.getpixel((50, 100)) == (0, 0, 0)         # top-left corner
    assert img.getpixel((350, y)) == (0, 0, 0)          # bottom-right corner
    assert img.getpixel((150, 100 + ROW_HEIGHT // 2)) == (0, 0, 0)  # column divider
    assert img.getpixel((100, 100 + ROW_HEIGHT)) == (0, 0, 0)       # row divider


def test_draw_table_right_aligns_numeric_columns():
    img, d = _blank()
    draw_table(d, (50, 100), ["Label", "Num"], [["x", "1"]], [100, 200])
    # inside the data row of the 2nd column (x 151..349), ink should hug the right side
    cell = img.crop((152, 100 + ROW_HEIGHT + 2, 349, 100 + 2 * ROW_HEIGHT - 2))
    bbox = cell.convert("L").point(lambda v: 255 if v < 128 else 0).getbbox()
    assert bbox is not None and bbox[0] > (349 - 152) // 2  # text starts in the right half


# ---------------------------------------------------------------- load_cases
@pytest.mark.parametrize("split, count", [("dev", 15), ("heldout", 15), ("all", 30)])
def test_load_cases_filters_by_split(split, count):
    cases = load_cases(GOLDEN, split)
    assert len(cases) == count
    if split != "all":
        assert all(c["split"] == split for c in cases)


def test_load_cases_keeps_file_order():
    assert load_cases(GOLDEN, "dev")[0]["id"] == "dev-01"


def test_load_cases_rejects_unknown_split():
    with pytest.raises(ValueError):
        load_cases(GOLDEN, "test")


def test_load_cases_rejects_bad_bill(tmp_path):
    bad = {"cases": [{"id": "x-01", "split": "dev", "document": {"type": "ke_bill"},
                      "bill": {"bill_month": "Sep-26", "name": "Someone"}}]}  # "name" is forbidden
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_cases(path, "dev")


def test_load_cases_allows_null_bill(tmp_path):
    ok = {"cases": [{"id": "x-13", "split": "dev", "document": {"type": "not_a_bill"}, "bill": None}]}
    path = tmp_path / "ok.json"
    path.write_text(json.dumps(ok), encoding="utf-8")
    assert [c["id"] for c in load_cases(path, "dev")] == ["x-13"]
