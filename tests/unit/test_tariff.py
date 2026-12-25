"""The tariff file: reading, validation and choosing a version (F4 AC1, AC2, AC5, AC6, AC15).

Most tests use the made-up tariff in tests/fakes.py (round numbers, not the
official rates), so a new real tariff cannot break them. A few tests load the
real file: if it is broken, CI fails before a deployment does.
"""
import ast
import json
import math
from datetime import date
from pathlib import Path

import pytest

from app.main import create_app
from app.services import tariff
from app.services.tariff import (
    TARIFF_FILE,
    TariffFileError,
    choose_version,
    expected_lines,
    find_slab_index,
    load_tariffs,
    parse_month,
    parse_tariffs,
)
from tests.fakes import MADE_UP_VERSION, made_up_tariffs, made_up_version, tariff_text

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_VERSION_ID = "SRO-279-2026-AnnexC"


def refused(*versions) -> str:
    """Parse versions that must be refused; returns the error message."""
    with pytest.raises(TariffFileError) as caught:
        parse_tariffs(tariff_text(*versions))
    return str(caught.value)


def with_slab(category: str, index: int, **changes) -> dict:
    version = made_up_version()
    version[category][index].update(changes)
    return version


# --- AC1: the real file loads ---


def test_the_real_tariff_file_loads_and_passes_every_rule():
    book = load_tariffs()

    assert REAL_VERSION_ID in [version.id for version in book.root]
    for version in book.root:
        assert version.source_url.startswith("https://")
        assert version.verified_on <= date.today()


def test_the_app_loads_the_tariff_when_it_starts():
    app = create_app()

    assert REAL_VERSION_ID in [version.id for version in app.state.tariffs.root]


def test_a_broken_tariff_file_stops_the_app_from_starting(tmp_path):
    broken = tmp_path / "broken.yaml"
    broken.write_text(tariff_text(made_up_version(source_url="http://example.org")),
                      encoding="utf-8")

    with pytest.raises(TariffFileError):
        create_app(tariff_file=broken)


def test_a_missing_tariff_file_stops_the_app_too(tmp_path):
    with pytest.raises(TariffFileError, match="cannot be read"):
        create_app(tariff_file=tmp_path / "no-such-file.yaml")


def test_the_tariff_file_is_deployed():
    # Vercel bundles every file not excluded; the Dockerfile copies tariffs/.
    vercel = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert "tariffs" not in vercel["functions"]["app/main.py"]["excludeFiles"]
    assert "COPY --chown=user tariffs ./tariffs" in (REPO_ROOT / "Dockerfile").read_text(
        encoding="utf-8")


def test_the_made_up_tariff_is_valid():
    assert made_up_tariffs().root[0].id == "TEST-ROUND-NUMBERS"


# --- AC1: what the validator refuses ---


@pytest.mark.parametrize("field", sorted(MADE_UP_VERSION))
def test_every_field_is_required(field):
    version = made_up_version()
    del version[field]

    assert field in refused(version)


def test_an_unknown_field_is_refused():
    assert "effective_to" in refused(made_up_version(effective_to=date(2026, 12, 31)))


def test_an_unknown_field_in_a_slab_is_refused():
    assert "note" in refused(with_slab("unprotected", 0, note="x"))


@pytest.mark.parametrize("url", ["http://example.org/t.pdf", "ftp://example.org/t.pdf",
                                 "https://", "example.org/t.pdf", ""])
def test_source_url_must_be_https(url):
    assert "source_url" in refused(made_up_version(source_url=url))


def test_verified_on_must_be_a_date():
    assert "verified_on" in refused(made_up_version(verified_on="not yet"))


@pytest.mark.parametrize("field", ["rate", "fixed_per_kw"])
@pytest.mark.parametrize("value", [0, -1, -0.01, math.nan, math.inf, -math.inf])
def test_rates_and_fixed_charges_must_be_finite_and_above_zero(field, value):
    assert field in refused(with_slab("unprotected", 1, **{field: value}))


def test_a_rate_written_as_text_is_refused():
    # strict: "20" in quotes is text, not a number.
    assert "rate" in refused(with_slab("unprotected", 1, rate="20"))


@pytest.mark.parametrize("value", [0, -5, math.nan])
def test_lifeline_rates_and_load_limit_must_be_above_zero(value):
    assert "lifeline_rates" in refused(made_up_version(lifeline_rates=[value]))
    assert "sanctioned_load_below_kw" in refused(made_up_version(sanctioned_load_below_kw=value))


def test_slabs_must_rise():
    assert "rising order" in refused(with_slab("unprotected", 2, upto=150))
    assert "rising order" in refused(with_slab("unprotected", 2, upto=200))  # equal is not rising
    assert "rising order" in refused(with_slab("protected", 1, upto=100))


def test_only_the_last_unprotected_slab_is_open_ended():
    assert "only the last" in refused(with_slab("unprotected", 2, upto=None))
    assert "must be open-ended" in refused(with_slab("unprotected", 4, upto=900))


def test_protected_slabs_all_have_an_upper_end():
    assert "protected slabs must all have an upper end" in refused(
        with_slab("protected", 1, upto=None))


def test_an_empty_slab_list_is_refused():
    assert "protected" in refused(made_up_version(protected=[]))


def test_first_month_after_last_month_is_refused():
    message = refused(made_up_version(first_bill_month="Dec-26", last_bill_month="Jan-26"))
    assert "after last_bill_month" in message


@pytest.mark.parametrize("month", ["Sept-26", "sep-26", "Abc-26", "Sep-2026", "09-26", "Sep 26",
                                   ""])
def test_bad_month_text_is_refused(month):
    assert "first_bill_month" in refused(made_up_version(first_bill_month=month))


def test_two_versions_covering_the_same_month_are_refused():
    first = made_up_version(id="A", first_bill_month="Jan-26", last_bill_month="Jun-26")
    second = made_up_version(id="B", first_bill_month="Jun-26", last_bill_month="Dec-26")

    assert "cover the same bill month" in refused(first, second)


def test_two_versions_with_the_same_id_are_refused():
    first = made_up_version(first_bill_month="Jan-26", last_bill_month="Jun-26")
    second = made_up_version(first_bill_month="Jul-26", last_bill_month="Dec-26")

    assert "same id" in refused(first, second)


@pytest.mark.parametrize("text", ["", "id: x", "- just text", "[]", "{{not yaml"])
def test_a_file_that_is_not_a_list_of_versions_is_refused(text):
    with pytest.raises(TariffFileError):
        parse_tariffs(text)


def test_the_error_says_where_the_problem_is():
    message = refused(with_slab("unprotected", 2, rate=0))

    assert "0.unprotected.2.rate" in message


def test_yaml_cannot_build_python_objects():
    # safe_load refuses tags that would run code while reading the file.
    with pytest.raises(TariffFileError, match="not valid YAML"):
        parse_tariffs("- !!python/object/apply:os.system ['echo hi']")


# --- AC2: choosing the version by bill month ---


@pytest.mark.parametrize("text, month", [
    ("Dec-26", (2026, 12)), ("Sep-26", (2026, 9)), ("Jan-27", (2027, 1)), ("Apr-26", (2026, 4)),
    ("Abc-26", None), ("sep-26", None), ("Sep-2026", None), ("", None), (None, None),
    ("Sep-٢٦", None),  # Arabic-Indic digits are not accepted
])
def test_parse_month(text, month):
    assert parse_month(text) == month


def test_months_are_compared_as_year_and_month_not_as_text():
    assert "Dec-26" < "Sep-26"  # why text comparison is wrong
    assert parse_month("Dec-26") > parse_month("Sep-26")
    assert parse_month("Jan-27") > parse_month("Dec-26")


@pytest.mark.parametrize("month, found", [
    ("Jan-26", True), ("Jun-26", True), ("Dec-26", True),  # both ends are included
    ("Dec-25", False), ("Jan-27", False),  # never the nearest version
    (None, False), ("Abc-26", False),
])
def test_choose_version_in_the_made_up_tariff(month, found):
    version = choose_version(made_up_tariffs(), month)

    assert (version is not None) == found


@pytest.mark.parametrize("month, found", [
    ("Mar-26", False), ("Apr-26", True), ("Sep-26", True), ("Dec-26", True),
])
def test_choose_version_in_the_real_file(month, found):
    # Mar-26 stays unchecked: a March bill can include days before 12 Feb 2026.
    version = choose_version(load_tariffs(), month)

    assert (version is not None) == found
    if found:
        assert version.id == REAL_VERSION_ID


def test_a_new_version_is_data_not_code():
    # AC15 / US-4.3: two versions in one file; each bill month finds its own.
    old = made_up_version(id="OLD", first_bill_month="Jan-26", last_bill_month="Jun-26")
    new = made_up_version(id="NEW", first_bill_month="Jul-26", last_bill_month="Dec-26")
    new["unprotected"][1]["rate"] = 25

    book = parse_tariffs(tariff_text(old, new))

    assert choose_version(book, "Jun-26").id == "OLD"
    assert choose_version(book, "Jul-26").id == "NEW"
    assert choose_version(book, "Jul-26").unprotected[1].rate == 25
    assert choose_version(book, "Jan-27") is None


# --- AC5, AC6: slabs and expected lines (made-up numbers) ---


def made_up():
    return made_up_tariffs().root[0]


@pytest.mark.parametrize("units, index", [
    (1, 0), (100, 0), (100.5, 1), (101, 1), (200, 1), (201, 2), (300, 2), (301, 3),
    (700, 3), (701, 4), (5000, 4),
])
def test_unprotected_slab_edges(units, index):
    assert find_slab_index(units, made_up().unprotected) == index


@pytest.mark.parametrize("units, index", [(100, 0), (101, 1), (200, 1), (201, None)])
def test_protected_slab_edges(units, index):
    assert find_slab_index(units, made_up().protected) == index


def test_unprotected_is_one_line_at_the_months_slab():
    assert expected_lines(250, made_up().unprotected, False) == [(250, 30, 7500.0)]


def test_protected_gets_the_previous_slab_for_the_first_units():
    assert expected_lines(160, made_up().protected, True) == [(100, 5, 500.0), (60, 8, 480.0)]


def test_protected_in_the_first_slab_is_one_line():
    assert expected_lines(80, made_up().protected, True) == [(80, 5, 400.0)]


def test_fractional_units_have_no_float_noise():
    lines = expected_lines(150.3, made_up().protected, True)

    assert lines[1].units == 50.3


@pytest.mark.parametrize("units", [None, 0, -5])
def test_no_units_no_lines(units):
    assert expected_lines(units, made_up().unprotected, False) == []


def test_above_the_protected_slabs_there_is_no_line():
    assert expected_lines(201, made_up().protected, True) == []


# --- AC6 with the official numbers of the version in use ---
# That version is never edited (a new SRO gets a new version), so these stay true.


def real_version():
    return next(version for version in load_tariffs().root if version.id == REAL_VERSION_ID)


def test_ac6_examples_with_the_official_table():
    version = real_version()

    assert expected_lines(250, version.unprotected, False) == [(250, 33.10, 8275.00)]
    assert expected_lines(160, version.protected, True) == [(100, 10.54, 1054.00),
                                                             (60, 13.01, 780.60)]
    assert len(expected_lines(80, version.protected, True)) == 1


# --- ADR-020: pure Python ---


def test_tariff_module_imports_no_web_framework_or_database():
    source = Path(tariff.__file__).read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module.split(".")[0])

    assert imported <= {"re", "datetime", "pathlib", "typing", "yaml", "pydantic"}
