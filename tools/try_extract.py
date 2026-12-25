"""Read ONE dev case with real AI calls and compare it with the golden set.

Usage (from the repo root, with the keys in .env):
    python tools/try_extract.py dev-01
    python tools/try_extract.py dev-01 --provider claude

- Uses the same adapters and chain as the app, but no database: calls are
  recorded in memory and printed (provider, outcome, time, tokens, cost).
- Refuses held-out cases (ho-...): they stay blind until the final run (ADR-005).
- Reads the frozen golden set, never writes it. Never prints a key.
- Each run costs real money (a few tenths of a cent per call).

Scoring rule (ADR-018, fixed before the first real call):
- Every leaf field of the golden case counts (list items one by one; an empty
  list counts as one field). Numbers match when equal (1 and 1.0 are equal).
- customer_type and installation_date are not printed on the synthetic
  images: they are not counted; a non-null value there is listed as "invented".
- previous_reading_date is never counted (typed by the user, always null).
"""
import argparse
import asyncio
import json
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    # "python tools/try_extract.py" puts tools/ on the path, not the repo root.
    sys.path.insert(0, str(REPO_ROOT))

GOLDEN_FILE = REPO_ROOT / "eval" / "golden_set_v1.json"
IMAGES = REPO_ROOT / "eval" / "images"
DEV_CASE = re.compile(r"^dev-\d{2}$")
NOT_PRINTED = ("bill.customer_type", "bill.installation_date")
NEVER_SCORED = ("bill.previous_reading_date",)
MISSING = "<missing>"


class RefusedCase(ValueError):
    pass


def check_case_id(case_id: str) -> None:
    """Allow only dev cases. Example: "dev-01" passes; "ho-01" raises RefusedCase."""
    if case_id.startswith("ho-"):
        raise RefusedCase(
            f"{case_id} is a held-out case. Held-out cases stay blind until the final "
            "run (ADR-005). Use a dev case, e.g. dev-01."
        )
    if not DEV_CASE.match(case_id):
        raise RefusedCase(f"{case_id!r} is not a dev case id. Use dev-01 to dev-15.")


def flatten(value, path: str = "") -> dict:
    """Nested data -> {path: leaf value}.

    Example: {"bill": {"meter_rows": [{"units_kwh": 250}]}}
          -> {"bill.meter_rows[0].units_kwh": 250}
    """
    if isinstance(value, dict):
        leaves = {}
        for key, item in value.items():
            leaves.update(flatten(item, f"{path}.{key}" if path else key))
        return leaves
    if isinstance(value, list):
        if not value:
            return {path: []}
        leaves = {}
        for index, item in enumerate(value):
            leaves.update(flatten(item, f"{path}[{index}]"))
        return leaves
    return {path: value}


def same(expected, got) -> bool:
    """Equal values; numbers compared as numbers (1 == 1.0)."""
    numbers = (int, float)
    if isinstance(expected, bool) or isinstance(got, bool):
        return expected == got
    if isinstance(expected, numbers) and isinstance(got, numbers):
        return math.isclose(expected, got, rel_tol=0, abs_tol=1e-9)
    return expected == got


def _skipped(path: str, prefixes: tuple[str, ...]) -> bool:
    return any(path == p or path.startswith(p + ".") or path.startswith(p + "[")
               for p in prefixes)


@dataclass
class Comparison:
    matching: int = 0
    total: int = 0
    differences: list = field(default_factory=list)  # (path, expected, got)
    invented: list = field(default_factory=list)  # (path, got)


def compare(expected: dict, got: dict) -> Comparison:
    """Apply the scoring rule (module docstring) to one case."""
    expected_leaves = flatten(expected)
    got_leaves = flatten(got)
    result = Comparison()
    for path, want in expected_leaves.items():
        if _skipped(path, NOT_PRINTED + NEVER_SCORED):
            continue
        result.total += 1
        have = got_leaves.get(path, MISSING)
        if have is not MISSING and same(want, have):
            result.matching += 1
        else:
            result.differences.append((path, want, have))
    for path, have in got_leaves.items():
        if _skipped(path, NOT_PRINTED):
            if have is not None and have != []:
                result.invented.append((path, have))
        elif path not in expected_leaves and not _skipped(path, NEVER_SCORED):
            result.differences.append((path, MISSING, have))  # extra, not counted in total
    return result


def golden_case(case_id: str) -> dict:
    golden = json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))
    for case in golden["cases"]:
        if case["id"] == case_id:
            return case
    raise RefusedCase(f"{case_id} is not in {GOLDEN_FILE.name}.")


def expected_answer(case: dict) -> dict:
    return {"document_type": case["document"]["type"], "bill": case["bill"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read one dev case with real AI calls.")
    parser.add_argument("case_id", help="a dev case, e.g. dev-01")
    parser.add_argument("--provider", choices=["gemini", "claude"],
                        help="use only this provider (default: the app's chain)")
    args = parser.parse_args(argv)

    try:
        check_case_id(args.case_id)
        case = golden_case(args.case_id)
    except RefusedCase as refused:
        print(f"Refused: {refused}")
        return 2

    image = IMAGES / f"{args.case_id}.png"
    if not image.is_file():
        print(f"{image} not found. Draw the images first: "
              "python tools/make_bill_images.py --split dev --out eval/images")
        return 2

    from dotenv import load_dotenv

    from app.core.config import Settings
    from app.core.errors import AppError
    from app.core.logging import configure_logging
    from app.services.extraction import build_providers, extract
    from app.services.prompt import PROMPT_VERSION
    from app.services.upload import require_supported_type
    from app.services.usage_log import InMemoryLogStore

    load_dotenv(REPO_ROOT / ".env")  # Settings does not read .env by itself
    configure_logging("INFO")
    settings = Settings()
    providers = build_providers(settings)
    if args.provider:
        providers = [p for p in providers if p.name == args.provider]
    if not providers:
        wanted = args.provider or "any provider"
        print(f"No API key for {wanted}. Set GEMINI_API_KEY / ANTHROPIC_API_KEY in .env.")
        return 2

    data = image.read_bytes()
    store = InMemoryLogStore()  # no database and no limits: one person, one run
    print(f"Case {args.case_id}, prompt {PROMPT_VERSION}, "
          f"providers: {', '.join(p.name for p in providers)}")
    try:
        extraction = asyncio.run(
            extract(data, require_supported_type(data), providers, store, settings)
        )
    except AppError as error:
        extraction = None
        print(f"Extraction failed: {error.code} ({error.status_code})")

    print("\nCalls:")
    print(f"  {'provider':<8} {'model':<18} {'outcome':<15} {'latency_ms':>10} "
          f"{'in_tokens':>9} {'out_tokens':>10} {'cost_usd':>10}")
    for row in store.rows:
        print(f"  {row.provider:<8} {row.model:<18} {row.outcome:<15} "
              f"{row.latency_ms!s:>10} {row.input_tokens!s:>9} {row.output_tokens!s:>10} "
              f"{row.cost_usd!s:>10}")
    total_cost = sum(row.cost_usd or 0 for row in store.rows)
    print(f"  total known cost: ${total_cost:.6f}")
    if extraction is None:
        return 1

    result = compare(expected_answer(case), extraction.result.model_dump(mode="json"))
    print(f"\nRead by: {extraction.read_by}")
    print(f"Matching fields: {result.matching} of {result.total}")
    for path, want, have in result.differences:
        print(f"  differs  {path}: expected {want!r}, got {have!r}")
    for path, have in result.invented:
        print(f"  invented {path}: {have!r} (not printed on the image)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
