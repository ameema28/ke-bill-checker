"""Score saved AI readings against the golden set (E1, ADR-021). Pure functions.

No AI call, no key, no file, no clock and no git in here: everything comes in
as an argument, so the same readings always give the same report text.
tools/run_eval.py reads the files and calls build_report().

Two separate scores:
- Fields: how many printed values the AI read right (the ADR-018 rule, taken
  unchanged from tools/try_extract.py).
- Checks: what the app would have told the user, with no human correction.
The counts are never merged into one number.
"""
from collections import Counter
from dataclasses import dataclass, field
from statistics import median

from app.schemas import ExtractionResult
from app.services.checks import CANT_CHECK, OK, WARN, find_refusal, run_checks
from app.services.tariff import TariffBook
from tools.try_extract import MISSING, compare, expected_answer

# P1 and B1 are in the golden set but not built, so they are not scored.
SCORED_CHECKS = ("A1", "A2", "A3", "A4", "A5", "R1", "R2", "M1", "M2")
NO_RESULT = "no result"
FINAL_STATUSES = ("read", "failed")  # a case with one of these is never read again

GROUPS = {
    "Header": (
        "document_type", "bill", "bill_month", "issue_date", "due_date", "sanctioned_load_kw",
        "connected_load_kw", "tariff_code", "reading_date", "no_of_months", "bill_charge_mode",
    ),
    "Meter rows": ("meter_rows",),
    "Usage history": ("usage_history",),
    "Charge and tax rows": ("charge_rows", "tax_rows"),
    "Totals and balances": (
        "electricity_charges", "taxes_and_duties", "current_month_total", "opening_balance",
        "payments_adjustment", "previous_dues", "remaining_dues", "current_bill_amount",
        "amount_payable_within_due_date", "lps_5_amount", "lps_10_amount",
        "amount_payable_with_5_lps", "amount_payable_with_10_lps",
    ),
}
GROUP_OF_FIELD = {name: group for group, names in GROUPS.items() for name in names}

# The one line that changes when another commit scores the same file.
SCORED_BY = "- Scored by commit: "


# --- fields ---


def group_of(path: str) -> str:
    """The report group of a field path.

    Example: "bill.charge_rows[2].rate" -> "Charge and tax rows".
    A field in no group is an error (KeyError), so a new schema field cannot
    drop out of the group table unnoticed.
    """
    name = path.removeprefix("bill.").split("[")[0].split(".")[0]
    return GROUP_OF_FIELD[name]


@dataclass
class FieldScore:
    matching: int = 0
    total: int = 0
    printed_matching: int = 0  # only fields with a value on the bill (golden value not null)
    printed_total: int = 0
    groups: dict = field(default_factory=lambda: {name: [0, 0] for name in GROUPS})
    differences: list = field(default_factory=list)  # (path, expected, got)
    invented: list = field(default_factory=list)  # (path, got)


def score_fields(case: dict, reading: dict | None) -> FieldScore:
    """Compare one reading with its golden case. No reading: every field is wrong.

    Example: dev-01 with one wrong digit -> matching 98, total 99, one difference.
    """
    expected = expected_answer(case)
    result = compare(expected, reading or {})
    wrong = {path for path, want, _ in result.differences if want is not MISSING}
    score = FieldScore(matching=result.matching, total=result.total,
                       differences=result.differences, invented=result.invented)
    # Compared with an empty reading, every scored field is a difference. That
    # gives the list of scored fields without writing the rule a second time.
    for path, want, _ in compare(expected, {}).differences:
        right = path not in wrong
        group = score.groups[group_of(path)]
        group[0] += right
        group[1] += 1
        if want is not None:
            score.printed_matching += right
            score.printed_total += 1
    return score


# --- checks ---


@dataclass
class Verdict:
    """What the app would have told the user for one reading."""

    status: str = NO_RESULT  # "report", "refused" or "no result"
    reason: str | None = None  # why it was refused
    overall: str | None = None
    checks: dict = field(default_factory=dict)  # check id -> ok | warn | cant_check
    warn_labels: dict = field(default_factory=dict)  # check id -> labels of the parts that warn


def judge(reading: dict | None, tariffs: TariffBook) -> Verdict:
    """Send the reading, uncorrected, through the app's refusals and checks.

    Examples: a clean bill -> Verdict("report", overall="ok", checks={"A1": "ok", ...});
    a receipt -> Verdict("refused", reason="not_a_bill"); None -> Verdict("no result").
    """
    if reading is None:
        return Verdict()
    result = ExtractionResult.model_validate(reading)
    refusal = find_refusal(result.document_type, result.bill)
    if refusal is not None:
        return Verdict(status="refused", reason=refusal.reason)
    if result.bill is None:
        return Verdict()
    report = run_checks(result.bill, tariffs)
    return Verdict(
        status="report",
        overall=report.overall,
        checks={check.id: check.status for check in report.checks},
        warn_labels={check.id: [part.label for part in check.parts if part.status == WARN]
                     for check in report.checks},
    )


@dataclass
class CaseScore:
    case: dict  # the golden case
    fields: FieldScore
    verdict: Verdict

    @property
    def id(self) -> str:
        return self.case["id"]

    @property
    def expects_report(self) -> bool:
        return self.case["expected"]["status"] == "report"

    def check_pairs(self) -> list[tuple[str, str, str]]:
        """(check, expected, got) for the scored checks; [] if a refusal is expected.

        A wrongly refused bill or an unreadable one has no checks, so each of
        its 9 checks gets "no result".
        """
        if not self.expects_report:
            return []
        expected = self.case["expected"]["checks"]
        return [(check, expected[check], self.verdict.checks.get(check, NO_RESULT))
                for check in SCORED_CHECKS]

    def row_named(self) -> bool | None:
        """Does a warning of the planted check name the right row? None: not asked.

        Example: dev-05 expects "Variable"; A2 warns on "Variable Upto 300 Units" -> True.
        """
        text = self.case["expected"].get("flagged_row_contains")
        if text is None:
            return None
        planted = [check for check, want, _ in self.check_pairs() if want == WARN]
        return any(text in label for check in planted
                   for label in self.verdict.warn_labels.get(check, []))

    def overall_right(self) -> bool:
        return self.verdict.overall == self.case["expected"].get("overall")

    def refusal_right(self) -> bool:
        return (self.verdict.status == "refused"
                and self.verdict.reason == self.case["expected"]["reason"])


def score_case(case: dict, reading: dict | None, tariffs: TariffBook) -> CaseScore:
    return CaseScore(case, score_fields(case, reading), judge(reading, tariffs))


def count_pairs(scores: list[CaseScore]) -> Counter:
    """How often each (expected, got) pair of check statuses occurs.

    Example: perfect dev readings -> {("ok", "ok"): 91, ("warn", "warn"): 8}.
    """
    return Counter((want, got) for score in scores for _, want, got in score.check_pairs())


# --- the saved file ---


def saved_reading(entry: dict | None) -> dict | None:
    """The final reading of one case in a result file, or None if it has none."""
    if entry is None or entry["status"] != "read":
        return None
    return entry["attempts"][-1]["result"]


def count_final(data: dict) -> int:
    """How many cases have a final result (read or failed)."""
    return sum(entry["status"] in FINAL_STATUSES for entry in data["cases"])


# --- the report ---


def of(part: int, whole: int) -> str:
    return f"{part} of {whole}"


def show(value) -> str:
    """A value as the report writes it. Examples: 33.1 -> `33.1`, None -> blank."""
    if value is MISSING:
        return "not in the list"
    if value is None:
        return "blank"
    return f"`{value!r}`"


def difference_lines(score: CaseScore, indent: str = "") -> list[str]:
    if score.verdict.status == NO_RESULT:
        return [f"{indent}- no result: all {score.fields.total} fields count as not matching"]
    if not score.fields.differences:
        return [f"{indent}- no field differences"]
    return [f"{indent}- {path}: expected {show(want)}, got {show(got)}"
            for path, want, got in score.fields.differences]


def got_text(verdict: Verdict) -> str:
    """Example: Verdict("refused", reason="tou") -> "refused (tou)"."""
    if verdict.status == "refused":
        return f"refused ({verdict.reason})"
    return verdict.overall or NO_RESULT


def expected_text(case: dict) -> str:
    expected = case["expected"]
    if expected["status"] == "refused":
        return f"refused ({expected['reason']})"
    return expected["overall"]


def table(head: list[str], rows: list[list[str]]) -> list[str]:
    lines = [head, ["---"] * len(head), *rows]
    return ["| " + " | ".join(line) + " |" for line in lines]


def field_section(scores: list[CaseScore], entries: dict) -> list[str]:
    fields = [score.fields for score in scores]
    rows = [
        ["All scored fields", of(sum(f.matching for f in fields), sum(f.total for f in fields))],
        ["Printed fields only", of(sum(f.printed_matching for f in fields),
                                   sum(f.printed_total for f in fields))],
    ]
    for name in GROUPS:
        rows.append([name, of(sum(f.groups[name][0] for f in fields),
                              sum(f.groups[name][1] for f in fields))])
    lines = ["## Fields", "", *table(["Fields", "Matching"], rows), "",
             "Lists are compared by position, so one missed row can count as many wrong fields.",
             "", "### Per bill", ""]
    rows = []
    for score in scores:
        entry = entries.get(score.id)
        read_by = "-"
        if entry is not None and entry["status"] == "read":
            read_by = entry["attempts"][-1]["read_by"]
        rows.append([score.id, entry["status"] if entry else "not read", read_by,
                     of(score.fields.matching, score.fields.total),
                     expected_text(score.case), got_text(score.verdict)])
    return lines + table(["Bill", "Status", "Read by", "Fields", "Expected", "Got"], rows) + [""]


def check_section(scores: list[CaseScore]) -> list[str]:
    pairs = count_pairs(scores)
    planted = sum(n for (want, _), n in pairs.items() if want == WARN)
    clean = sum(n for (want, _), n in pairs.items() if want == OK)
    unknown = sum(n for (want, _), n in pairs.items() if want == CANT_CHECK)
    reports = [score for score in scores if score.expects_report]
    refusals = [score for score in scores if not score.expects_report]
    named = [score.row_named() for score in reports if score.row_named() is not None]

    rows = [
        ["Errors caught", of(pairs[WARN, WARN], planted)],
        ["Missed errors: the app said OK", of(pairs[WARN, OK], planted)],
        ["Missed errors: the app said Can't check", of(pairs[WARN, CANT_CHECK], planted)],
        ["Missed errors: no result", of(pairs[WARN, NO_RESULT], planted)],
        ["False alarms", of(pairs[OK, WARN], clean)],
        ["Not checked: the app said Can't check", of(pairs[OK, CANT_CHECK], clean)],
        ["Not checked: no result", of(pairs[OK, NO_RESULT], clean)],
    ]
    if unknown:
        # Its own line, so these checks do not drop out of the count.
        rows.append(["Can't check expected, and the app said so",
                     of(pairs[CANT_CHECK, CANT_CHECK], unknown)])
    rows += [
        ["Right row named", of(sum(named), len(named))],
        ["Overall result right", of(sum(score.overall_right() for score in reports), len(reports))],
        ["Refusals right (status and reason)",
         of(sum(score.refusal_right() for score in refusals), len(refusals))],
    ]
    return ["## Checks", "",
            "The readings go into the checks without any correction by a person.", "",
            *table(["Count", "Result"], rows), ""]


def problem_section(scores: list[CaseScore]) -> list[str]:
    """Every false alarm and missed error, with the field differences of its bill."""
    lines = ["## False alarms and missed errors", ""]
    found = False
    for score in scores:
        for check, want, got in score.check_pairs():
            if want == OK and got == WARN:
                kind = "false alarm"
                labels = "; ".join(score.verdict.warn_labels[check])
                detail = f"expected OK, warned on: {labels}"
            elif want == WARN and got != WARN:
                kind = "missed error"
                detail = f"expected a warning, got {got}"
                if score.verdict.status == "refused":
                    detail += f" (the bill was {got_text(score.verdict)})"
            else:
                continue
            found = True
            lines.append(f"- **{score.id} {check}: {kind}.** {detail}")
            lines += difference_lines(score, indent="  ")
    return lines + ([] if found else ["None."]) + [""]


def difference_section(scores: list[CaseScore]) -> list[str]:
    lines = ["## All field differences", ""]
    wrong = [score for score in scores if score.fields.differences]
    for score in wrong:
        lines += [f"**{score.id}**", "", *difference_lines(score), ""]
    if not wrong:
        lines += ["None.", ""]
    lines += ["## Invented values", "", "Values in fields that are not printed on the images.", ""]
    invented = [f"- {score.id} {path}: {show(got)}"
                for score in scores for path, got in score.fields.invented]
    return lines + (invented or ["None."]) + [""]


def seconds(milliseconds: float) -> str:
    return f"{milliseconds / 1000:.1f} s"


def call_section(data: dict) -> list[str]:
    attempts = [(entry, attempt) for entry in data["cases"] for attempt in entry["attempts"]]
    tries = [one for _, attempt in attempts for one in attempt["tries"]]
    # A retry is a second try at the same provider within one attempt.
    retries = sum(later["provider"] == earlier["provider"]
                  for _, attempt in attempts
                  for earlier, later in zip(attempt["tries"], attempt["tries"][1:]))
    latencies = [one["latency_ms"] for one in tries if one["latency_ms"] is not None]
    known = [one["cost_usd"] for one in tries if one["cost_usd"] is not None]
    read_by = Counter(entry["attempts"][-1]["read_by"] for entry in data["cases"]
                      if entry["status"] == "read")
    outcomes = Counter(one["outcome"] for one in tries)
    interrupted = sum(attempt["status"] == "started" for _, attempt in attempts)
    done = count_final(data)

    rows = [
        ["Calls", str(len(tries))],
        ["Call outcomes", ", ".join(f"{name} {n}" for name, n in sorted(outcomes.items())) or "-"],
        ["Retries", str(retries)],
        ["Bills read by", ", ".join(f"{name} {n}" for name, n in sorted(read_by.items())) or "-"],
        ["Median time per call", seconds(median(latencies)) if latencies else "-"],
        ["Maximum time per call", seconds(max(latencies)) if latencies else "-"],
        ["Total known cost", f"${sum(known):.6f}"],
        ["Tries with unknown cost", str(len(tries) - len(known))],
        ["Known cost per bill", f"${sum(known) / done:.6f} ({done} bills)" if done else "-"],
        ["Interrupted attempts (calls and cost unknown)", str(interrupted)],
    ]
    lines = ["## Calls, time and cost", "", *table(["Measure", "Value"], rows), "",
             "### Attempts without an answer", ""]
    unanswered = []
    for entry, attempt in attempts:
        if attempt["status"] in FINAL_STATUSES:
            continue
        kind = "interrupted" if attempt["status"] == "started" else "no reply"
        names = ", ".join(f"{one['provider']} {one['outcome']}" for one in attempt["tries"])
        unanswered.append(f"- {entry['id']}, {attempt['started_at']}: {kind}"
                          + (f" ({names})" if names else "")
                          + f"; the bill ended as: {entry['status']}")
    return lines + (unanswered or ["None."]) + [""]


def build_report(name: str, data: dict, cases: list[dict], tariffs: TariffBook,
                 scored_by: str) -> str:
    """The whole report as Markdown. Used for the screen and for the .md file.

    name: the result file's name. cases: the golden cases of its split.
    scored_by: the commit that runs the scoring. Same input -> same text.
    """
    header = data["header"]
    entries = {entry["id"]: entry for entry in data["cases"]}
    scores = [score_case(case, saved_reading(entries.get(case["id"])), tariffs) for case in cases]
    if header["split"] == "dev":
        kind = "Dev set: used for tuning, not blind."
    else:
        kind = f"Held-out set: read once at tag {header['tag']}."
    chain = ", ".join(f"{one['name']} ({one['model']})" for one in header["providers"])
    tree = "clean tree" if header["tree_clean"] else "DIRTY tree: this commit is not the exact code"

    lines = [f"# Evaluation report: {name}", "", f"**{kind}**", ""]
    if data["status"] != "finished":
        lines += [f"**Incomplete: {count_final(data)} of {len(cases)} read.** Bills not read yet "
                  "count as no result.", ""]
    lines += [
        f"- Read by commit: {header['git_commit'][:7]} ({tree})",
        f"{SCORED_BY}{scored_by}",
        f"- Started: {header['started_at']}; app {header['app_version']}, "
        f"prompt {header['prompt_version']}",
        f"- AI services, in order: {chain}",
        f"- Tariff: {', '.join(header['tariff_ids'])}",
        f"- Golden set SHA-256: {header['golden_sha256']}",
        "",
    ]
    lines += field_section(scores, entries)
    lines += check_section(scores)
    lines += problem_section(scores)
    lines += difference_section(scores)
    lines += call_section(data)
    return "\n".join(lines).rstrip() + "\n"


def same_numbers(one: str, other: str) -> bool:
    """True if two reports differ at most in the commit that scored them."""
    def body(text: str) -> list[str]:
        return [line for line in text.splitlines() if not line.startswith(SCORED_BY)]

    return body(one) == body(other)
