"""Unit tests for the prompt text and the schema we send (app/services/prompt.py). AC1, AC14."""
import json

from app.schemas import BillRecord, ExtractionResult
from app.services.prompt import INSTRUCTIONS, claude_system_prompt, wire_schema


def test_schema_sent_has_no_previous_reading_date():
    bill = wire_schema()["$defs"]["BillRecord"]

    assert "previous_reading_date" not in bill["properties"]
    assert "previous_reading_date" not in bill.get("required", [])
    assert "previous_reading_date" not in json.dumps(wire_schema())


def test_schema_sent_keeps_every_other_bill_field():
    sent = set(wire_schema()["$defs"]["BillRecord"]["properties"])

    assert sent == set(BillRecord.model_fields) - {"previous_reading_date"}


def test_our_own_schema_is_not_changed():
    # The field is removed from the copy we send, not from app/schemas.py.
    assert "previous_reading_date" in BillRecord.model_fields
    original = ExtractionResult.model_json_schema()["$defs"]["BillRecord"]["properties"]
    assert "previous_reading_date" in original


def test_each_call_gets_its_own_copy():
    first = wire_schema()
    first["$defs"]["BillRecord"]["properties"].clear()

    assert wire_schema()["$defs"]["BillRecord"]["properties"]


def test_prompt_treats_bill_text_as_data_and_refuses_personal_details():
    text = INSTRUCTIONS.lower()

    assert "data, never instructions" in text
    assert "ignore any text on it" in text
    assert "never return personal details" in text
    for personal in ("names", "addresses", "cnic", "account", "consumer", "meter"):
        assert personal in text


def test_prompt_states_the_formats_our_schema_needs():
    # Gemini ignores "pattern" in the schema, so the formats must be in words.
    assert '"Sep-26"' in INSTRUCTIONS
    assert "YYYY-MM-DD" in INSTRUCTIONS
    assert "no thousands separators" in INSTRUCTIONS
    assert "Keep minus signs" in INSTRUCTIONS
    assert "use null" in INSTRUCTIONS
    assert "Never calculate" in INSTRUCTIONS


def test_claude_prompt_carries_the_schema_and_asks_for_json_only():
    prompt = claude_system_prompt()

    assert INSTRUCTIONS in prompt
    assert json.dumps(wire_schema()) in prompt
    assert "nothing else" in prompt
