"""Unit tests for tools/try_extract.py: the case-id guard and the scoring rule.
No AI call and no .env is ever used here.
"""
import copy

import pytest

from tools import try_extract
from tools.try_extract import RefusedCase, check_case_id, compare, expected_answer, golden_case


@pytest.mark.parametrize("case_id", ["ho-01", "ho-15"])
def test_held_out_case_is_refused(case_id):
    with pytest.raises(RefusedCase, match="held-out"):
        check_case_id(case_id)


@pytest.mark.parametrize("case_id", ["dev-1", "dev-01.png", "../dev-01", ""])
def test_anything_but_a_dev_id_is_refused(case_id):
    with pytest.raises(RefusedCase):
        check_case_id(case_id)


def test_main_refuses_held_out_before_doing_anything(monkeypatch, capsys):
    def must_not_load(*args, **kwargs):
        raise AssertionError("golden set or .env was read")

    monkeypatch.setattr(try_extract, "golden_case", must_not_load)

    assert try_extract.main(["ho-01"]) == 2
    assert "held-out" in capsys.readouterr().out


def perfect_reading():
    answer = expected_answer(golden_case("dev-01"))
    answer = copy.deepcopy(answer)
    # The app always returns these two as null (not printed / typed by the user).
    answer["bill"]["customer_type"] = None
    answer["bill"]["installation_date"] = None
    answer["bill"]["previous_reading_date"] = None
    return answer


def test_perfect_reading_matches_every_scored_field():
    result = compare(expected_answer(golden_case("dev-01")), perfect_reading())

    assert result.matching == result.total > 50
    assert result.differences == []
    assert result.invented == []


def test_not_printed_and_user_typed_fields_are_not_counted():
    expected = expected_answer(golden_case("dev-01"))
    leaves = try_extract.flatten(expected)
    left_out = {"bill.customer_type", "bill.installation_date", "bill.previous_reading_date"}

    result = compare(expected, perfect_reading())

    # The golden set has "REGULAR" in customer_type; the reading has null.
    assert expected["bill"]["customer_type"] == "REGULAR"
    assert result.total == len(leaves) - len(left_out & set(leaves))
    assert all(path not in left_out for path, *_ in result.differences)


def test_value_in_a_not_printed_field_is_listed_as_invented():
    reading = perfect_reading()
    reading["bill"]["customer_type"] = "REGULAR"

    result = compare(expected_answer(golden_case("dev-01")), reading)

    assert result.invented == [("bill.customer_type", "REGULAR")]
    assert result.matching == result.total  # still not counted either way


def test_one_wrong_number_is_one_difference():
    reading = perfect_reading()
    reading["bill"]["charge_rows"][2]["rate"] = 0.45  # golden: -0.45

    result = compare(expected_answer(golden_case("dev-01")), reading)

    assert result.matching == result.total - 1
    assert result.differences == [("bill.charge_rows[2].rate", -0.45, 0.45)]


def test_whole_numbers_match_their_float_form():
    reading = perfect_reading()
    reading["bill"]["sanctioned_load_kw"] = 1.0  # golden: 1

    result = compare(expected_answer(golden_case("dev-01")), reading)

    assert result.matching == result.total


def test_extra_row_is_listed_but_does_not_change_the_total():
    expected = expected_answer(golden_case("dev-01"))
    reading = perfect_reading()
    reading["bill"]["charge_rows"].append(
        {"kind": "other", "label": "Extra", "units": None, "rate": None, "amount": 1.0})

    result = compare(expected, reading)

    assert result.total == compare(expected, perfect_reading()).total
    assert result.matching == result.total
    assert any(path.startswith("bill.charge_rows[6]") for path, *_ in result.differences)
