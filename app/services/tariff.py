"""The official tariff: read it, validate it, choose a version (F4, ADR-020).

Rates live in ONE place, tariffs/ke_residential.yaml, never in Python code.
This module reads that file with yaml.safe_load (which builds plain lists,
dicts, numbers and dates, never Python objects) and validates it with strict
Pydantic models. The app loads it once when it starts (app/main.py), so a
broken file stops the app instead of giving wrong answers later; a test loads
the real file, so CI catches a mistake before a deployment does.

Plain Python only: no AI call, no database, no web framework.
"""
import re
from datetime import date
from pathlib import Path
from typing import Annotated, NamedTuple

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    ValidationError,
    field_validator,
    model_validator,
)

TARIFF_FILE = Path(__file__).resolve().parents[2] / "tariffs" / "ke_residential.yaml"

MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class TariffFileError(ValueError):
    """The tariff file cannot be used. The app must not start with it."""


def parse_month(text) -> tuple[int, int] | None:
    """A month as printed on the bill -> (year, month), or None if it is not one.

    Months are compared as (year, month), never as text: as text "Dec-26"
    comes before "Sep-26". Two-digit years are 20xx.
    Examples: parse_month("Dec-26") -> (2026, 12), parse_month("Apr-26") -> (2026, 4),
    parse_month("Abc-26") -> None, parse_month("Sep-2026") -> None, parse_month(None) -> None
    """
    if not isinstance(text, str):
        return None
    # [0-9], not \d: \d also accepts digits from other scripts.
    match = re.fullmatch(r"([A-Z][a-z]{2})-([0-9]{2})", text)
    if match is None or match.group(1) not in MONTH_NAMES:
        return None
    return 2000 + int(match.group(2)), MONTH_NAMES.index(match.group(1)) + 1


# --- the shape of the file ---

# A rate, a fixed charge or a load: a real number above 0 (no NaN, no infinity).
PositiveNumber = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Text = Annotated[str, Field(min_length=1)]


class Strict(BaseModel):
    # extra="forbid": a misspelt or unknown field is an error, not ignored.
    # strict=True: no guessing, e.g. the text "33.10" is not turned into a number.
    # frozen=True: nothing can change the rates after the file was checked.
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Slab(Strict):
    """One line of the official table: units up to `upto` (null = no upper end)."""

    upto: Annotated[int, Field(gt=0)] | None  # no default: it must be written, null allowed
    rate: PositiveNumber  # Rs per unit (kWh)
    fixed_per_kw: PositiveNumber  # Rs per kW of sanctioned load per month


def check_rising(slabs: list[Slab], name: str) -> None:
    """Each slab's upper end must be above the one before."""
    limits = [slab.upto for slab in slabs if slab.upto is not None]
    if any(later <= earlier for earlier, later in zip(limits, limits[1:])):
        raise ValueError(f"{name} slabs must be in rising order")


class TariffVersion(Strict):
    """One official tariff, used for the bill months it names (both included)."""

    id: Text
    source_title: Text
    source_url: Text
    source_pages: Text
    effective_from: date
    first_bill_month: Text
    last_bill_month: Text
    rules_as_of: date
    verified_on: date  # the date a person compared the rates with the source
    sanctioned_load_below_kw: PositiveNumber
    lifeline_rates: list[PositiveNumber]  # only to recognise a lifeline bill
    protected: Annotated[list[Slab], Field(min_length=1)]
    unprotected: Annotated[list[Slab], Field(min_length=1)]

    @field_validator("source_url")
    @classmethod
    def url_is_https(cls, url: str) -> str:
        # The page shows this link to people; only https is ever linked.
        if not url.startswith("https://") or len(url) <= len("https://"):
            raise ValueError("source_url must start with https://")
        return url

    @field_validator("first_bill_month", "last_bill_month")
    @classmethod
    def is_a_month(cls, text: str) -> str:
        if parse_month(text) is None:
            raise ValueError("must be a month written like Apr-26")
        return text

    @model_validator(mode="after")
    def months_and_slabs_make_sense(self):
        if self.first > self.last:
            raise ValueError("first_bill_month is after last_bill_month")
        # Protected slabs end at a number: there is no protected rate above them.
        if any(slab.upto is None for slab in self.protected):
            raise ValueError("protected slabs must all have an upper end (upto)")
        # Only the last unprotected slab has no upper end, and it must have
        # none, so every number of units has a rate.
        if any(slab.upto is None for slab in self.unprotected[:-1]):
            raise ValueError("only the last unprotected slab may be open-ended (upto: null)")
        if self.unprotected[-1].upto is not None:
            raise ValueError("the last unprotected slab must be open-ended (upto: null)")
        check_rising(self.protected, "protected")
        check_rising(self.unprotected, "unprotected")
        return self

    @property
    def first(self) -> tuple[int, int]:
        return parse_month(self.first_bill_month)

    @property
    def last(self) -> tuple[int, int]:
        return parse_month(self.last_bill_month)

    def covers(self, month: tuple[int, int]) -> bool:
        """True if this version is used for that bill month (both ends included)."""
        return self.first <= month <= self.last


class TariffBook(RootModel[Annotated[list[TariffVersion], Field(min_length=1)]]):
    """Every tariff version in the file. At most one may cover a bill month."""

    model_config = ConfigDict(strict=True, frozen=True)

    @model_validator(mode="after")
    def one_version_per_month(self):
        ids = [version.id for version in self.root]
        if len(ids) != len(set(ids)):
            raise ValueError("two versions have the same id")
        in_order = sorted(self.root, key=lambda version: version.first)
        for earlier, later in zip(in_order, in_order[1:]):
            if later.first <= earlier.last:
                raise ValueError(f"versions {earlier.id} and {later.id} cover the same bill month")
        return self


# --- reading the file ---


def describe(error: ValidationError) -> str:
    """Pydantic's errors as one line: where in the file, and what is wrong.

    Example: "0.unprotected.2.rate: Input should be greater than 0"
    """
    problems = []
    for item in error.errors():
        place = ".".join(str(step) for step in item["loc"]) or "file"
        problems.append(f"{place}: {item['msg']}")
    return "; ".join(problems)


def parse_tariffs(text: str) -> TariffBook:
    """The text of a tariff file -> a checked TariffBook, or TariffFileError.

    Example: parse_tariffs(TARIFF_FILE.read_text()) -> TariffBook with one
    version, "SRO-279-2026-AnnexC".
    """
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise TariffFileError(f"The tariff file is not valid YAML: {error}") from None
    try:
        return TariffBook.model_validate(data)
    except ValidationError as error:
        raise TariffFileError(f"The tariff file is invalid: {describe(error)}") from None


def load_tariffs(path: Path = TARIFF_FILE) -> TariffBook:
    """Read and check the tariff file. Called once, when the app starts."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as error:
        raise TariffFileError(f"The tariff file cannot be read: {error}") from None
    return parse_tariffs(text)


# --- using it ---


def choose_version(book: TariffBook, bill_month: str | None) -> TariffVersion | None:
    """The version whose bill months include this one, or None.

    Never the nearest version: a month outside every version is not checked.
    Examples (real file, Apr-26 to Dec-26): "Apr-26" and "Dec-26" -> the SRO 279
    version; "Mar-26", "Jan-27", None or "Abc-26" -> None.
    """
    month = parse_month(bill_month)
    if month is None:
        return None
    for version in book.root:
        if version.covers(month):
            return version
    return None


def find_slab_index(units: float, slabs: list[Slab]) -> int | None:
    """The position of the slab that holds this many units, or None if none does.

    A slab holds units up to and including its upper end.
    Examples with ends 100, 200, open: 100 -> 0, 101 -> 1, 200 -> 1, 201 -> 2.
    Protected ends 100, 200: 201 -> None (no protected rate above 200).
    """
    for index, slab in enumerate(slabs):
        if slab.upto is None or units <= slab.upto:
            return index
    return None


class ExpectedLine(NamedTuple):
    """One variable line as the official table gives it."""

    units: float
    rate: float
    amount: float


def line(units: float, rate: float) -> ExpectedLine:
    return ExpectedLine(units=units, rate=rate, amount=round(units * rate, 2))


def expected_lines(units: float | None, slabs: list[Slab],
                   previous_slab_benefit: bool) -> list[ExpectedLine]:
    """The variable charge lines the official table gives for this many units.

    Without the benefit (unprotected): all units at the rate of the month's slab.
    With the benefit of one previous slab (protected): the units up to the
    previous slab's upper end at that slab's rate, the rest at the month's slab.
    Missing, 0 or negative units, or no slab for them -> [] (nothing to compare).
    Examples (real table):
        expected_lines(250, unprotected, False) -> [(250, 33.10, 8275.00)]
        expected_lines(160, protected, True)    -> [(100, 10.54, 1054.00), (60, 13.01, 780.60)]
        expected_lines(80, protected, True)     -> [(80, 10.54, 843.20)]
    """
    if units is None or units <= 0:
        return []
    index = find_slab_index(units, slabs)
    if index is None:
        return []
    slab = slabs[index]
    if not previous_slab_benefit or index == 0:
        return [line(units, slab.rate)]
    previous = slabs[index - 1]
    # round(..., 4) removes float noise such as 150.3 - 100 = 50.30000000000001.
    return [line(float(previous.upto), previous.rate),
            line(round(units - previous.upto, 4), slab.rate)]
