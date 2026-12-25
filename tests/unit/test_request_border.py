"""Unit tests for the request border of POST /check (F3 AC9, ADR-019).

find_unsafe_number catches what Pydantic lets through (NaN, infinity, huge
numbers); the message functions name a field in plain words without ever
repeating what was sent. Numbers are invented.
"""
import math

import pytest

from app.core.errors import check_request_message, describe_location, unsafe_number_message
from app.models.api import LARGEST_NUMBER, CheckRequest, find_unsafe_number, is_unsafe_number


def request_with(**bill_fields) -> CheckRequest:
    bill = {
        "charge_rows": [
            {"kind": "fixed", "label": "Fixed Charges", "units": 1, "rate": 400, "amount": 400.0},
            {"kind": "variable", "label": "Variable", "units": 200, "rate": 20, "amount": 4000.0},
        ],
        "no_of_months": 1,
    }
    bill.update(bill_fields)
    return CheckRequest.model_validate({"document_type": "ke_bill", "bill": bill})


def test_pydantic_alone_accepts_nan_and_infinity():
    # The reason the border check exists: these all parse without an error.
    parsed = request_with(electricity_charges="NaN", taxes_and_duties=float("inf"))

    assert math.isnan(parsed.bill.electricity_charges)
    assert math.isinf(parsed.bill.taxes_and_duties)


@pytest.mark.parametrize(
    "value, unsafe",
    [
        (float("nan"), True),
        (float("inf"), True),
        (float("-inf"), True),
        (1e300, True),
        (LARGEST_NUMBER + 0.01, True),
        (-(LARGEST_NUMBER + 0.01), True),
        (LARGEST_NUMBER, False),
        (12020.24, False),
        (0.0, False),
        (10**400, True),  # a huge whole number must not crash the check
        ("NORM", False),
        (None, False),
    ],
)
def test_is_unsafe_number(value, unsafe):
    assert is_unsafe_number(value) is unsafe


def test_a_clean_request_has_no_unsafe_number():
    assert find_unsafe_number(request_with()) is None


def test_finds_a_nan_inside_a_row():
    parsed = request_with()
    parsed.bill.charge_rows[1].rate = float("nan")

    assert find_unsafe_number(parsed) == ("bill", "charge_rows", 1, "rate")


@pytest.mark.parametrize(
    "fields, location",
    [
        ({"electricity_charges": "Infinity"}, ("bill", "electricity_charges")),
        ({"current_month_total": 1e300}, ("bill", "current_month_total")),
        ({"no_of_months": 10**12}, ("bill", "no_of_months")),
        ({"meter_rows": [{"register_name": "Energy", "units_kwh": "-Infinity"}]},
         ("bill", "meter_rows", 0, "units_kwh")),
        ({"usage_history": [{"month": "Jan-26", "units": float("nan")}]},
         ("bill", "usage_history", 0, "units")),
    ],
)
def test_finds_unsafe_numbers_anywhere(fields, location):
    assert find_unsafe_number(request_with(**fields)) == location


# --- plain words ---


@pytest.mark.parametrize(
    "location, words",
    [
        (("body", "bill", "charge_rows", 1, "rate"), "Charges, row 2: rate"),
        (("body", "bill", "tax_rows", 0, "amount"), "Taxes, row 1: amount"),
        (("body", "bill", "meter_rows", 0), "Meter, row 1"),
        (("bill", "bill_month"), "Bill month"),
        (("body", "document_type"), "Document type"),
        (("body", "bill"), "Bill"),
        (("body", "bill", "something_new"), "a field"),  # unknown names are never repeated
    ],
)
def test_describe_location(location, words):
    assert describe_location(location) == words


def test_unsafe_number_message():
    assert unsafe_number_message(("bill", "charge_rows", 1, "rate")) == (
        "Charges, row 2: rate is not a usable number. Please correct it and try again."
    )


@pytest.mark.parametrize(
    "error, message",
    [
        ({"type": "float_parsing", "loc": ("body", "bill", "charge_rows", 1, "rate"),
          "input": "PRIVATE-7"},
         "Charges, row 2: rate is not valid. Please correct it and try again."),
        ({"type": "missing", "loc": ("body", "document_type"), "input": {}},
         "Document type is missing."),
        ({"type": "extra_forbidden", "loc": ("body", "cnic"), "input": "PRIVATE-7"},
         "The request has a field we do not accept."),
        ({"type": "extra_forbidden", "loc": ("body", "bill", "tax_rows", 2, "account_no"),
          "input": "PRIVATE-7"},
         "The request has a field we do not accept (in Taxes, row 3)."),
        ({"type": "json_invalid", "loc": ("body", 12), "input": {}},
         "The request is not valid JSON."),
        ({"type": "missing", "loc": ("body",), "input": None},
         "The request must be a JSON object with document_type and bill."),
        ({"type": "string_pattern_mismatch", "loc": ("body", "bill", "bill_month"),
          "input": "PRIVATE-7"},
         "Bill month is not valid. Please write it like Sep-26."),
        ({"type": "string_pattern_mismatch",
          "loc": ("body", "bill", "usage_history", 3, "month"), "input": "PRIVATE-7"},
         "Usage history, row 4: month is not valid. Please write it like Sep-26."),
        ({"type": "missing", "loc": ("body", "bill", "usage_history", 0, "month"), "input": {}},
         "Usage history, row 1: month is missing. Please write it like Sep-26."),
    ],
)
def test_check_request_message_never_repeats_value_or_unknown_name(error, message):
    text = check_request_message([error])

    assert text == message
    assert "PRIVATE-7" not in text
    assert "cnic" not in text and "account_no" not in text
