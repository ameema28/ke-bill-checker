"""The evaluation (E1, ADR-021): score saved AI readings against the golden set.

Usage (from the repo root):
    python tools/run_eval.py score eval/results/dev-run1.json

`score` makes no AI call and needs no key and no .env. It can be repeated.
The method and its reasons: docs/EVALUATION.md and docs/DECISIONS.md, ADR-021.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    # "python tools/run_eval.py" puts tools/ on the path, not the repo root.
    sys.path.insert(0, str(REPO_ROOT))

from app.services.tariff import load_tariffs  # noqa: E402 (after the sys.path fix)
from tools.eval_score import build_report, count_final, same_numbers  # noqa: E402
from tools.make_bill_images import load_cases  # noqa: E402

FINISHED, STOPPED_EARLY, REFUSED = 0, 1, 2  # exit codes, as in try_extract.py
ID_PREFIX = {"dev": "dev-", "heldout": "ho-"}


class Refused(Exception):
    """The tool will not do this. The message says why; nothing was read."""


@dataclass(frozen=True)
class Paths:
    root: Path

    @property
    def golden(self) -> Path:
        return self.root / "eval" / "golden_set_v1.json"

    @property
    def frozen(self) -> Path:
        return self.root / "eval" / "FROZEN.sha256"

    @property
    def results(self) -> Path:
        return self.root / "eval" / "results"


# --- git ---


@dataclass(frozen=True)
class GitState:
    commit: str  # full hash of HEAD
    clean: bool  # no change outside eval/results/
    tags: tuple[str, ...] = ()  # tags on HEAD

    @property
    def label(self) -> str:
        """Example: "91ed7ba", or "91ed7ba-dirty" when files were changed."""
        return self.commit[:7] + ("" if self.clean else "-dirty")


def read_git_state(root: Path) -> GitState:
    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                              encoding="utf-8")
        if done.returncode != 0:
            raise Refused(f"git {args[0]} failed: {done.stderr.strip()}")
        return done.stdout.strip()

    return GitState(
        commit=git("rev-parse", "HEAD"),
        # Result files change during a run, so they do not make the tree dirty.
        clean=not git("status", "--porcelain", "--untracked-files=all", "--", ".",
                      ":(exclude)eval/results"),
        tags=tuple(git("tag", "--points-at", "HEAD").splitlines()),
    )


# --- everything a test replaces ---


@dataclass(frozen=True)
class Env:
    paths: Paths = Paths(REPO_ROOT)
    git: Callable[[Path], GitState] = read_git_state


# --- golden set and result files ---


def golden_hash(paths: Paths) -> str:
    """The golden set's SHA-256. Refused if it is not the frozen one."""
    actual = hashlib.sha256(paths.golden.read_bytes()).hexdigest()
    if actual != paths.frozen.read_text(encoding="utf-8").strip():
        raise Refused("The golden set does not match eval/FROZEN.sha256. Nothing was run.")
    return actual


def split_cases(paths: Paths, split: str) -> list[dict]:
    """The golden cases of one split. The id and the split field must agree."""
    cases = load_cases(paths.golden, split)
    if not all(case["id"].startswith(ID_PREFIX[split]) for case in cases):
        raise Refused(f"A case in the {split} split has an id that does not start with "
                      f"{ID_PREFIX[split]!r}.")
    return cases


def load_data(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise Refused(f"{path} cannot be read.") from None
    except json.JSONDecodeError:
        raise Refused(f"{path} is not a result file.") from None


# --- score ---


def save_report(result_file: Path, report: str, commit: str) -> str:
    """Write the report next to the result file. Never replaces another report.

    Returns the sentence for the screen. Same numbers as the existing report:
    it is kept. Other numbers: dev-run1.rescored-<commit>.md is written.
    """
    first = result_file.with_suffix(".md")
    target, number = first, 1
    while target.exists():
        if same_numbers(target.read_text(encoding="utf-8"), report):
            return f"Same numbers as {target.name}, which was kept."
        # A dirty tree can give a second, different report for the same commit.
        extra = "" if number == 1 else f"-{number}"
        target = result_file.with_name(f"{result_file.stem}.rescored-{commit}{extra}.md")
        number += 1
    target.write_text(report, encoding="utf-8", newline="\n")
    if target == first:
        return f"Report written to {target}"
    return (f"WARNING: the numbers differ from {first.name}, which was kept. "
            f"The new report was written to {target}")


def score_file(path: Path, env: Env) -> int:
    """Print the report of a result file; save it if the run is finished."""
    data = load_data(path)
    header = data["header"]
    if golden_hash(env.paths) != header["golden_sha256"]:
        raise Refused("This file was made with another golden set.")
    cases = split_cases(env.paths, header["split"])
    finished = data["status"] == "finished"
    if header["split"] == "heldout" and not finished:
        # No totals: a half-read held-out set must not be looked at (AC 13).
        print(f"incomplete, {count_final(data)} of {len(cases)} read")
        return STOPPED_EARLY

    commit = env.git(env.paths.root).label
    report = build_report(path.name, data, cases, load_tariffs(), commit)
    print(report)
    if finished:
        print(save_report(path, report, commit))
        return FINISHED
    print("The run is not finished, so no report file was written.")
    return STOPPED_EARLY


# --- command line ---


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate the AI chain on the golden set.")
    commands = parser.add_subparsers(dest="command", required=True)
    score = commands.add_parser("score", help="score a result file (free, no AI call)")
    score.add_argument("file", type=Path)
    return parser


def main(argv: list[str] | None = None, env: Env = Env()) -> int:
    args = build_parser().parse_args(argv)
    try:
        return score_file(args.file, env)
    except Refused as refused:
        print(f"Refused: {refused}")
        return REFUSED


if __name__ == "__main__":
    # A Windows console may not know every character the AI returned.
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
