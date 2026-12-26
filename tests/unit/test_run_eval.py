"""Unit tests for tools/run_eval.py: reading, saving, stopping, and the guards.

No network, no .env and no real AI call: the providers are scripted fakes.
Every test works in its own folder (tmp_path) with a small MADE-UP golden
file. Its bills are copies of dev cases under made-up ids (dev-91, ho-91).
The real held-out cases are never opened here.
AC numbers refer to docs/REQUIREMENTS.md, section E1.
"""
import copy
import hashlib
import json
import subprocess

import pytest

from app.services.tariff import load_tariffs
from tests.fakes import golden_case
from tests.unit.test_eval_score import perfect_reading, saved
from tools import run_eval
from tools.run_eval import Env, GitState, Paths

COMMIT = "a" * 40


def made_up_case(case_id: str, copy_of: str) -> dict:
    case = copy.deepcopy(golden_case(copy_of))
    case["id"] = case_id
    case["split"] = "dev" if case_id.startswith("dev-") else "heldout"
    return case


# Receipts (copies of dev-13) are quick to draw and have a short reply.
CASES = ([made_up_case("dev-91", "dev-01"), made_up_case("dev-92", "dev-05")]
         + [made_up_case(f"dev-{n}", "dev-13") for n in (93, 94, 95)]
         + [made_up_case("ho-91", "dev-01")]
         + [made_up_case(f"ho-{n}", "dev-13") for n in (92, 93)])


@pytest.fixture
def paths(tmp_path) -> Paths:
    """A small repo folder with the made-up golden set and its fingerprint."""
    result = Paths(tmp_path)
    result.results.mkdir(parents=True)
    result.golden.write_text(json.dumps({"cases": CASES}), encoding="utf-8")
    freeze(result)
    return result


def freeze(paths: Paths) -> str:
    fingerprint = hashlib.sha256(paths.golden.read_bytes()).hexdigest()
    paths.frozen.write_text(fingerprint + "\n", encoding="utf-8")
    return fingerprint


def fixed_git(**changes):
    state = GitState(**{"commit": COMMIT, "clean": True, "tags": (), **changes})
    return lambda root: state


def write_results(paths: Paths, name: str, split="dev", status="finished", readings=None):
    """Save a result file for the made-up cases, all read perfectly by default."""
    cases = [case for case in CASES if case["split"] == split]
    if readings is None:
        readings = {case["id"]: perfect_reading(case) for case in cases}
    data = saved(readings, status=status, split=split)
    data["header"]["golden_sha256"] = paths.frozen.read_text(encoding="utf-8").strip()
    data["header"]["tariff_ids"] = [version.id for version in load_tariffs().root]
    path = paths.results / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# --- score (AC7) ---


def test_score_prints_and_saves_the_same_report(paths, capsys):
    path = write_results(paths, "dev-run1.json")

    assert run_eval.main(["score", str(path)], Env(paths=paths, git=fixed_git())) == 0

    report = path.with_suffix(".md").read_text(encoding="utf-8")
    assert report in capsys.readouterr().out
    assert "| Errors caught | 1 of 1 |" in report  # dev-92 is a copy of dev-05
    assert "Scored by commit: aaaaaaa" in report


def test_scoring_twice_gives_the_same_text(paths, capsys):
    path = write_results(paths, "dev-run1.json")
    env = Env(paths=paths, git=fixed_git())

    run_eval.main(["score", str(path)], env)
    first = path.with_suffix(".md").read_bytes()
    run_eval.main(["score", str(path)], env)

    assert path.with_suffix(".md").read_bytes() == first
    assert "Same numbers as dev-run1.md, which was kept." in capsys.readouterr().out
    assert len(list(paths.results.glob("*.md"))) == 1


def test_another_commit_with_the_same_numbers_keeps_the_report(paths):
    path = write_results(paths, "dev-run1.json")
    run_eval.main(["score", str(path)], Env(paths=paths, git=fixed_git()))
    run_eval.main(["score", str(path)], Env(paths=paths, git=fixed_git(commit="c" * 40)))

    assert [report.name for report in paths.results.glob("*.md")] == ["dev-run1.md"]
    assert "Scored by commit: aaaaaaa" in path.with_suffix(".md").read_text(encoding="utf-8")


def test_other_numbers_go_into_a_rescored_file(paths, capsys, monkeypatch):
    path = write_results(paths, "dev-run1.json")
    run_eval.main(["score", str(path)], Env(paths=paths, git=fixed_git()))
    first = path.with_suffix(".md").read_bytes()
    # Later code that judges the bills differently.
    monkeypatch.setattr("tools.eval_score.find_refusal", lambda document_type, bill: None)

    run_eval.main(["score", str(path)], Env(paths=paths, git=fixed_git(commit="c" * 40)))

    assert path.with_suffix(".md").read_bytes() == first
    rescored = paths.results / "dev-run1.rescored-ccccccc.md"
    assert "| Refusals right (status and reason) | 0 of 3 |" in rescored.read_text(encoding="utf-8")
    assert "WARNING: the numbers differ from dev-run1.md" in capsys.readouterr().out


def test_an_unfinished_dev_run_is_printed_but_not_saved(paths, capsys):
    path = write_results(paths, "dev-run1.json", status="started",
                         readings={"dev-91": perfect_reading(CASES[0])})

    assert run_eval.main(["score", str(path)], Env(paths=paths, git=fixed_git())) == 1
    assert "Incomplete: 1 of 5 read." in capsys.readouterr().out
    assert not list(paths.results.glob("*.md"))


def test_an_unfinished_held_out_file_shows_no_totals(paths, capsys):
    path = write_results(paths, "heldout-v1.json", split="heldout", status="started",
                         readings={"ho-92": {"document_type": "not_a_bill", "bill": None}})

    assert run_eval.main(["score", str(path)], Env(paths=paths, git=fixed_git())) == 1
    assert capsys.readouterr().out == "incomplete, 1 of 3 read\n"
    assert not list(paths.results.glob("*.md"))


def test_a_file_from_another_golden_set_is_refused(paths, capsys):
    path = write_results(paths, "dev-run1.json")
    paths.golden.write_text(json.dumps({"cases": CASES[:2]}), encoding="utf-8")
    freeze(paths)

    assert run_eval.main(["score", str(path)], Env(paths=paths, git=fixed_git())) == 2
    assert "another golden set" in capsys.readouterr().out


@pytest.mark.parametrize("content", [None, "not json"])
def test_a_missing_or_broken_file_is_refused(paths, content):
    path = paths.results / "dev-run1.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")

    assert run_eval.main(["score", str(path)], Env(paths=paths, git=fixed_git())) == 2


# --- git ---


def test_git_state_of_a_real_repository(tmp_path):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                        "-c", "commit.gpgsign=false", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    git("init")
    (tmp_path / "code.py").write_text("x = 1\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-m", "first")
    git("tag", "eval-v1")
    state = run_eval.read_git_state(tmp_path)
    assert len(state.commit) == 40 and state.clean and state.tags == ("eval-v1",)

    (tmp_path / "eval" / "results").mkdir(parents=True)
    (tmp_path / "eval" / "results" / "dev-run1.json").write_text("{}", encoding="utf-8")
    assert run_eval.read_git_state(tmp_path).clean  # result files are ignored

    (tmp_path / "new.py").write_text("y = 2\n", encoding="utf-8")
    dirty = run_eval.read_git_state(tmp_path)
    assert not dirty.clean and dirty.label.endswith("-dirty")
