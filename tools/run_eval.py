"""The evaluation (E1, ADR-021): read the golden bills with real AI, then score them.

Usage (from the repo root):
    python tools/run_eval.py read --split dev --out eval/results/dev-run1.json
    python tools/run_eval.py read --split dev --out eval/results/dev-run1.json --continue
    python tools/run_eval.py score eval/results/dev-run1.json
    python tools/run_eval.py read --split heldout --tag eval-v1 --out eval/results/heldout-v1.json

The held-out set is read ONCE, at a tag, from a clean tree (ADR-005, ADR-021).
`read` makes real, PAID calls with the keys in .env. It draws each bill fresh,
sends it through the app's own chain, saves after every bill, and stops before
it can pass its cost limit. It asks before the first call.
`score` makes no AI call and needs no key and no .env. It can be repeated.
The method and its reasons: docs/EVALUATION.md and docs/DECISIONS.md, ADR-021.
"""
import argparse
import asyncio
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    # "python tools/run_eval.py" puts tools/ on the path, not the repo root.
    sys.path.insert(0, str(REPO_ROOT))

from app.core.config import Settings  # noqa: E402 (after the sys.path fix)
from app.core.errors import AppError  # noqa: E402
from app.services.costs import cost_usd  # noqa: E402
from app.services.extraction import TRIES_PER_PROVIDER, build_providers, extract  # noqa: E402
from app.services.prompt import PROMPT_VERSION  # noqa: E402
from app.services.providers.base import Provider  # noqa: E402
from app.services.tariff import load_tariffs  # noqa: E402
from app.services.usage_log import InMemoryLogStore, utc_now  # noqa: E402
from tools.eval_score import (  # noqa: E402
    FINAL_STATUSES,
    build_report,
    count_final,
    same_numbers,
)
from tools.make_bill_images import load_cases, render_case  # noqa: E402

DEFAULT_MAX_COST_USD = 0.25
# An image and our prompt stay far below this, so it gives a safe maximum price.
MAX_INPUT_TOKENS = 10_000
# Measured: the first 5 live reads cost $0.022503 (25 Dec 2026, docs/DEPLOY.md),
# when one Gemini try had a maximum price of $0.0375.
MEASURED_COST_PER_READ_USD = 0.0045
MAX_TRY_COST_WHEN_MEASURED_USD = 0.0375

# With one of these outcomes the AI did answer, even if no tokens were reported.
REPLY_OUTCOMES = frozenset({"ok", "invalid_output", "blocked"})
MAX_NO_REPLY_ATTEMPTS = 3  # then the case is "failed" and the run goes on

HELDOUT_NAME = re.compile(r"heldout-[a-z0-9-]+\.json")
HELDOUT_SENTENCE = "run held-out once"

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
    heldout_in_history: bool = False  # some commit of any branch has a held-out result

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
        # Checking out the tag makes a result file committed later disappear
        # from the folder, so the folder alone cannot show an earlier run.
        heldout_in_history=bool(git("log", "--all", "--full-history", "--format=%h", "--",
                                    "eval/results/heldout-*")),
    )


# --- everything a test replaces ---


def load_real_chain() -> tuple[Settings, list[Provider]]:
    """The app's settings and AI services, with the keys from .env."""
    from dotenv import load_dotenv

    from app.core.logging import configure_logging

    load_dotenv(REPO_ROOT / ".env")  # Settings does not read .env by itself
    configure_logging("INFO")
    settings = Settings()
    return settings, build_providers(settings)


@dataclass(frozen=True)
class Env:
    paths: Paths = Paths(REPO_ROOT)
    git: Callable[[Path], GitState] = read_git_state
    load_chain: Callable[[], tuple[Settings, list[Provider]]] = load_real_chain
    ask: Callable[[str], str] = input
    now: Callable[[], datetime] = utc_now
    chain_args: dict = field(default_factory=dict)  # a fake clock and sleep for extract()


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


def save_data(path: Path, data: dict) -> None:
    """Write the whole file to a temp file, then swap it in.

    A crash while writing leaves the old file whole. On Windows another program
    (such as a virus scanner) can hold the file for a moment, so the swap is
    tried a few times: a paid reading must not be lost to that.
    """
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as file:
        json.dump(data, file, indent=1, ensure_ascii=False)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())
    for wait_s in (0.1, 0.3, 1.0, None):
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if wait_s is None:
                raise
            time.sleep(wait_s)


# --- cost ---


def max_try_cost(model: str, max_output_tokens: int, at: datetime) -> float:
    """The most one try can cost at this moment. 0 for a model without a price:
    the chain never calls it.

    Example (Gemini, December 2026): 10,000 in + 8,000 out -> 0.0375.
    """
    return cost_usd(model, MAX_INPUT_TOKENS, max_output_tokens, at) or 0.0


def case_reserve(header: dict, at: datetime) -> float:
    """The most one bill can cost: every try of every AI service at the maximum price.

    Example (Gemini + Claude, December 2026): 2 x 0.0375 + 2 x 0.005 = 0.085.
    """
    return sum(TRIES_PER_PROVIDER * max_try_cost(one["model"], header["max_output_tokens"], at)
               for one in header["providers"])


def spent_usd(data: dict) -> float:
    """What the file has spent so far, with unknown costs at their maximum.

    An interrupted attempt ("started") counts as a full reserve: we cannot know
    how many calls it made.
    """
    header, total = data["header"], 0.0
    for entry in data["cases"]:
        for attempt in entry["attempts"]:
            if attempt["status"] == "started":
                total += case_reserve(header, datetime.fromisoformat(attempt["started_at"]))
            for one in attempt["tries"]:
                if one["cost_usd"] is not None:
                    total += one["cost_usd"]
                else:
                    total += max_try_cost(one["model"], header["max_output_tokens"],
                                          datetime.fromisoformat(one["created_at"]))
    return total


def expected_cost(header: dict, bills: int, at: datetime) -> float:
    """About what these bills will cost: the measured average, scaled to today's price."""
    model = header["providers"][0]["model"]
    today = max_try_cost(model, Settings.model_fields["MAX_OUTPUT_TOKENS"].default, at)
    return bills * MEASURED_COST_PER_READ_USD * today / MAX_TRY_COST_WHEN_MEASURED_USD


# --- read ---


def attempt_status(was_read: bool, tries: list[dict]) -> str:
    """read, failed (the AI answered, but not usably) or no_reply (no answer at all).

    Examples: two timeouts -> "no_reply"; a cut-off reply and a timeout -> "failed".
    """
    if was_read:
        return "read"
    answered = any(one["outcome"] in REPLY_OUTCOMES or one["input_tokens"] is not None
                   or one["output_tokens"] is not None for one in tries)
    return "failed" if answered else "no_reply"


def read_image(image: bytes, providers: list[Provider], settings: Settings, env: Env) -> dict:
    """One bill through the app's chain -> what the result file keeps of it."""
    # No limits in this store: the cost limit is checked between bills, so the
    # chain behaves exactly as in the app.
    store = InMemoryLogStore(now=env.now)
    extraction, error = None, None
    try:
        extraction = asyncio.run(extract(image, "png", providers, store, settings,
                                         now=env.now, **env.chain_args))
    except AppError as caught:
        error = caught.code
    tries = [{"provider": row.provider, "model": row.model, "outcome": row.outcome,
              "created_at": row.created_at.isoformat(), "latency_ms": row.latency_ms,
              "input_tokens": row.input_tokens, "output_tokens": row.output_tokens,
              "cost_usd": row.cost_usd} for row in store.rows]
    return {
        "status": attempt_status(extraction is not None, tries),
        "read_by": extraction.read_by if extraction else None,
        "error": error,
        # Through JSON text, like the app's reply to the page (a NaN becomes null).
        "result": json.loads(extraction.result.model_dump_json()) if extraction else None,
        "tries": tries,
    }


def read_case(case: dict, data: dict, out: Path, providers: list[Provider],
              settings: Settings, env: Env) -> dict:
    """Draw and read one bill, saving before and after the call. Returns its entry."""
    with tempfile.TemporaryDirectory() as folder:
        image = render_case(case, folder).read_bytes()

    entry = next((one for one in data["cases"] if one["id"] == case["id"]), None)
    if entry is None:
        entry = {"id": case["id"], "status": "started", "attempts": []}
        data["cases"].append(entry)
    attempt = {"started_at": env.now().isoformat(), "status": "started",
               "image_sha256": hashlib.sha256(image).hexdigest(),
               "read_by": None, "error": None, "result": None, "tries": []}
    entry["attempts"].append(attempt)
    entry["status"] = "started"
    # Saved before the call: if the program dies now, the file shows that a
    # call may have been made and paid for.
    save_data(out, data)

    attempt.update(read_image(image, providers, settings, env))
    entry["status"] = attempt["status"]
    no_replies = sum(one["status"] == "no_reply" for one in entry["attempts"])
    if entry["status"] == "no_reply" and no_replies >= MAX_NO_REPLY_ATTEMPTS:
        entry["status"] = "failed"
    save_data(out, data)
    return entry


def cases_left(cases: list[dict], data: dict) -> list[dict]:
    """The bills without a final result, in golden order."""
    final = {entry["id"] for entry in data["cases"] if entry["status"] in FINAL_STATUSES}
    return [case for case in cases if case["id"] not in final]


def read_cases(cases: list[dict], data: dict, out: Path, providers: list[Provider],
               settings: Settings, env: Env) -> None:
    """Read the bills that are left, one by one, until done or stopped."""
    limit = data["runs"][-1]["max_cost_usd"]
    stopped = None
    for case in cases_left(cases, data):
        spent, reserve = spent_usd(data), case_reserve(data["header"], env.now())
        if not round(spent + reserve, 6) <= limit:
            stopped = (f"cost limit: ${spent:.4f} counted so far, and one more bill can cost up "
                       f"to ${reserve:.4f}; the limit is ${limit:.4f}")
            break
        entry = read_case(case, data, out, providers, settings, env)
        print(f"{case['id']}: {entry['status']} ({len(entry['attempts'][-1]['tries'])} call(s))")
        if entry["status"] == "no_reply":
            stopped = f"no AI service replied for {case['id']}"
            break

    left = len(cases_left(cases, data))
    data["runs"][-1]["stopped"] = stopped
    if left == 0:
        data["status"] = "finished"
    save_data(out, data)
    if stopped:
        print(f"\nStopped: {stopped}. Bills left: {left}. "
              "Repeat the command with --continue to go on.")


def make_header(args, state: GitState, fingerprint: str, settings: Settings,
                providers: list[Provider], env: Env) -> dict:
    return {
        "split": args.split,
        "tag": args.tag,
        "started_at": env.now().isoformat(),
        "git_commit": state.commit,
        "tree_clean": state.clean,
        "app_version": settings.APP_VERSION,
        "prompt_version": PROMPT_VERSION,
        "providers": [{"name": one.name, "model": one.model} for one in providers],
        "max_output_tokens": settings.MAX_OUTPUT_TOKENS,
        "golden_sha256": fingerprint,
        "tariff_ids": [version.id for version in load_tariffs().root],
        "max_cost_usd": args.max_cost_usd,
    }


def check_same_version(old: dict, new: dict) -> None:
    """--continue only goes on with exactly what started the file."""
    may_differ = {"started_at", "max_cost_usd"}
    changed = [name for name in new if name not in may_differ and old.get(name) != new[name]]
    if changed:
        raise Refused("This file was started with something else: " + ", ".join(changed)
                      + ". One file belongs to one version of the code.")


def check_out_name(out: Path, split: str, paths: Paths) -> None:
    """Result files go into eval/results/, which the clean-tree check leaves out."""
    if out.resolve().parent != paths.results.resolve() or out.suffix != ".json":
        raise Refused("--out must be a .json file in eval/results/.")
    if split == "heldout" and not HELDOUT_NAME.fullmatch(out.name):
        raise Refused("A held-out result file must be named heldout-<name>.json, in small letters.")
    if split == "dev" and out.name.lower().startswith("heldout"):
        raise Refused("A dev result file must not start with 'heldout'.")


def check_heldout(args, state: GitState, paths: Paths) -> None:
    """The guards of the once-only held-out run (AC 13)."""
    if args.provider:
        raise Refused("--provider is for dev only. Held-out uses the app's own chain.")
    if not args.tag:
        raise Refused("The held-out run needs --tag, e.g. --tag eval-v1.")
    if not state.clean:
        raise Refused("The working tree is not clean. Commit or remove your changes first.")
    if args.tag not in state.tags:
        raise Refused(f"HEAD does not have the tag {args.tag}.")
    if args.go_on:
        return  # an unfinished run may go on; check_same_version compares tag and commit
    if any(paths.results.glob("heldout-*")):
        raise Refused("A held-out result file exists. The held-out set is read once. "
                      "Only an unfinished run may go on, with --continue.")
    if state.heldout_in_history:
        raise Refused("The git history has a held-out result file. The held-out set is read once.")


def confirmed(env: Env, question: str, answers: tuple[str, ...]) -> bool:
    try:
        return env.ask(question).strip().lower() in answers
    except EOFError:  # no keyboard, e.g. in a script
        return False


def read_command(args, env: Env) -> int:
    """Check everything first, ask, then read. Nothing is created before the answer."""
    paths, out = env.paths, args.out
    fingerprint = golden_hash(paths)
    check_out_name(out, args.split, paths)
    state = env.git(paths.root)
    if args.split == "heldout":
        check_heldout(args, state, paths)
    elif args.tag:
        raise Refused("--tag is only for the held-out run.")
    if args.go_on and not out.exists():
        raise Refused(f"{out} does not exist, so there is nothing to continue.")
    if not args.go_on and out.exists():
        raise Refused(f"{out} exists and is never overwritten. Use --continue to finish it, "
                      "or another name.")
    cases = split_cases(paths, args.split)

    settings, providers = env.load_chain()
    if args.provider:
        providers = [one for one in providers if one.name == args.provider]
    if not providers:
        raise Refused("No AI key found for this run. Set the keys in .env.")
    header = make_header(args, state, fingerprint, settings, providers, env)
    if args.go_on:
        data = load_data(out)
        check_same_version(data["header"], header)
    else:
        data = {"format": 1, "status": "started", "header": header, "runs": [], "cases": []}

    left = len(cases_left(cases, data))
    if left == 0:
        print("Every bill has a final result. Nothing to read.")
        return score_file(out, env)
    reserve = case_reserve(header, env.now())
    if reserve == 0:
        raise Refused("No AI service has a price for today, so the chain would not call any.")
    if reserve > args.max_cost_usd:
        raise Refused(f"One bill can cost up to ${reserve:.4f}, which is over the limit of "
                      f"${args.max_cost_usd:.4f}.")

    print(f"Split: {args.split}. Commit: {state.label}. Prompt: {PROMPT_VERSION}.")
    print("AI services, in order: " + ", ".join(f"{one.name} ({one.model})" for one in providers))
    print(f"Bills to read: {left} of {len(cases)}.")
    print(f"Expected cost: about ${expected_cost(header, left, env.now()):.2f}. "
          f"Already counted: ${spent_usd(data):.4f}. Limit: ${args.max_cost_usd:.2f}.")
    if args.split == "heldout" and not args.go_on:
        print("The held-out set is read ONCE. After this start, a second run is refused.")
        question, answers = f"Type '{HELDOUT_SENTENCE}' to start: ", (HELDOUT_SENTENCE,)
    else:
        question, answers = "These are real, paid AI calls. Start? (y/n) ", ("y", "yes")
    if not confirmed(env, question, answers):
        print("Not started. No call was made.")
        return REFUSED

    data["runs"].append({"started_at": env.now().isoformat(),
                         "max_cost_usd": args.max_cost_usd, "stopped": None})
    out.parent.mkdir(parents=True, exist_ok=True)  # git does not keep an empty folder
    save_data(out, data)
    try:
        read_cases(cases, data, out, providers, settings, env)
    except KeyboardInterrupt:
        print("\nInterrupted. Every finished bill is saved; --continue goes on.")
        return STOPPED_EARLY
    print()
    return score_file(out, env)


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


def dollars(text: str) -> float:
    """A cost limit from the command line: a normal number above 0.

    "nan" would pass every comparison unnoticed, so it is refused here.
    """
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError("must be a number above 0")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate the AI chain on the golden set.")
    commands = parser.add_subparsers(dest="command", required=True)
    read = commands.add_parser("read", help="read the bills with real, paid AI calls")
    read.add_argument("--split", choices=["dev", "heldout"], required=True)
    read.add_argument("--out", type=Path, required=True, help="eval/results/<name>.json")
    read.add_argument("--continue", dest="go_on", action="store_true",
                      help="read only the bills that have no answer yet")
    read.add_argument("--provider", choices=["gemini", "claude"],
                      help="use only this AI service (default: the app's chain)")
    read.add_argument("--max-cost-usd", type=dollars, default=DEFAULT_MAX_COST_USD)
    read.add_argument("--tag", help="held-out only: the git tag that HEAD must have")
    score = commands.add_parser("score", help="score a result file (free, no AI call)")
    score.add_argument("file", type=Path)
    return parser


def main(argv: list[str] | None = None, env: Env = Env()) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "read":
            return read_command(args, env)
        return score_file(args.file, env)
    except Refused as refused:
        print(f"Refused: {refused}")
        return REFUSED


if __name__ == "__main__":
    # A Windows console may not know every character the AI returned.
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
