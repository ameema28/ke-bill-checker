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
from datetime import datetime, timezone

import pytest

from app.core.config import Settings
from app.services.providers.base import Usage
from app.services.tariff import load_tariffs
from tests.fakes import CHRISTMAS_EVE, Fail, FakeClock, FakeProvider, Hang, Ok, golden_case
from tests.unit.test_eval_score import perfect_reading, saved
from tools import run_eval
from tools.make_bill_images import render_case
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


# --- read: a fake world ---

RECEIPT = '{"document_type": "not_a_bill", "bill": null}'
DEV_REPLIES = [json.dumps(perfect_reading(case)) for case in CASES[:2]] + [RECEIPT] * 3


class World:
    """One evaluation folder with scripted AI services and a scripted keyboard."""

    def __init__(self, paths, gemini=(), claude=None, answers=("y",), now=CHRISTMAS_EVE, **git):
        self.paths = paths
        self.clock = FakeClock()
        self.gemini = FakeProvider("gemini", gemini, self.clock)
        self.claude = None if claude is None else FakeProvider("claude", claude, self.clock)
        self.questions = []
        self.answers = list(answers)
        self.chain_loads = 0
        self.env = Env(paths=paths, git=fixed_git(**git), load_chain=self.load_chain,
                       ask=self.ask, now=lambda: now,
                       chain_args={"clock": self.clock, "sleep": self.clock.sleep})

    def load_chain(self):
        self.chain_loads += 1
        settings = Settings(GEMINI_API_KEY="SECRET-KEY-1", ANTHROPIC_API_KEY="SECRET-KEY-2")
        return settings, [one for one in (self.gemini, self.claude) if one is not None]

    def ask(self, question):
        self.questions.append(question)
        return self.answers.pop(0)

    @property
    def out(self):
        return self.paths.results / "dev-run1.json"

    def read(self, *extra, split="dev", out=None):
        return run_eval.main(
            ["read", "--split", split, "--out", str(out or self.out), *extra], self.env)

    def data(self, out=None):
        return json.loads((out or self.out).read_text(encoding="utf-8"))

    def statuses(self, out=None):
        return [(entry["id"], entry["status"]) for entry in self.data(out)["cases"]]


def replies(*texts):
    return [Ok(text) for text in texts]


NO_ANSWER = [Fail("rate_limited"), Fail("rate_limited")]  # both tries of one provider


# --- read: a whole run (AC1, 2, 3) ---


def test_a_full_run_is_saved_and_scored(paths, capsys):
    world = World(paths, replies(*DEV_REPLIES))

    assert world.read() == 0

    data = world.data()
    assert data["status"] == "finished"
    assert world.statuses() == [(f"dev-{n}", "read") for n in range(91, 96)]
    header = data["header"]
    assert header["split"] == "dev" and header["git_commit"] == COMMIT and header["tree_clean"]
    assert header["started_at"] == "2026-12-24T12:00:00+00:00"
    assert header["prompt_version"] == run_eval.PROMPT_VERSION
    assert header["providers"] == [{"name": "gemini", "model": "gemini-3.8-flash"}]
    assert header["golden_sha256"] == paths.frozen.read_text(encoding="utf-8").strip()
    assert header["max_cost_usd"] == 0.25 and header["app_version"] and header["tariff_ids"]
    attempt = data["cases"][0]["attempts"][0]
    assert attempt["read_by"] == "gemini"
    assert attempt["result"]["bill"]["bill_month"] == "Sep-26"
    assert attempt["tries"] == [{
        "provider": "gemini", "model": "gemini-3.8-flash", "outcome": "ok",
        "created_at": "2026-12-24T12:00:00+00:00", "latency_ms": 1000,
        "input_tokens": 2000, "output_tokens": 1000, "cost_usd": 0.00525}]
    assert "| Errors caught | 1 of 1 |" in capsys.readouterr().out
    assert (paths.results / "dev-run1.md").is_file()


def test_the_first_run_makes_the_results_folder(paths):
    paths.results.rmdir()

    assert World(paths, replies(*DEV_REPLIES)).read() == 0
    assert (paths.results / "dev-run1.md").is_file()


def test_no_key_reaches_the_file_or_the_screen(paths, capsys):
    world = World(paths, replies(*DEV_REPLIES))
    world.read()

    saved_text = "".join(file.read_text(encoding="utf-8") for file in paths.results.iterdir())
    assert "SECRET-KEY" not in saved_text + capsys.readouterr().out


def test_the_images_are_drawn_fresh(paths, tmp_path):
    # An old image of the same bill, which must not be used.
    old = paths.root / "eval" / "images" / "dev-91.png"
    old.parent.mkdir()
    old.write_bytes(b"old image")
    world = World(paths, replies(*DEV_REPLIES))
    world.read()

    fresh = render_case(CASES[0], tmp_path / "again").read_bytes()
    assert (world.data()["cases"][0]["attempts"][0]["image_sha256"]
            == hashlib.sha256(fresh).hexdigest())


def test_a_nan_from_the_ai_is_saved_as_null(paths):
    reading = json.loads(DEV_REPLIES[0])
    reading["bill"]["sanctioned_load_kw"] = float("nan")
    world = World(paths, replies(json.dumps(reading), *DEV_REPLIES[1:]))
    world.read()

    assert world.data()["cases"][0]["attempts"][0]["result"]["bill"]["sanctioned_load_kw"] is None


def test_provider_option_uses_only_that_service(paths):
    world = World(paths, gemini=[], claude=replies(*DEV_REPLIES))

    assert world.read("--provider", "claude") == 0
    assert world.gemini.calls == 0 and world.claude.calls == 5
    assert world.data()["header"]["providers"] == [{"name": "claude", "model": "claude-haiku-5-5"}]


# --- crash safety (AC3, 6) ---


class PowerCut(BaseException):
    """Stands for a crash: nothing in the program catches it."""


class CrashStep(Ok):
    @property
    def takes(self):
        raise PowerCut

    @takes.setter
    def takes(self, value):
        pass


def test_a_crash_after_case_3_leaves_3_saved_cases_and_a_trace(paths, capsys):
    world = World(paths, [*replies(*DEV_REPLIES[:3]), CrashStep(RECEIPT)])
    with pytest.raises(PowerCut):
        world.read()

    assert world.statuses() == [("dev-91", "read"), ("dev-92", "read"), ("dev-93", "read"),
                                ("dev-94", "started")]
    assert world.data()["status"] == "started"
    # The interrupted bill counts at the full reserve: two tries at the maximum price.
    assert run_eval.spent_usd(world.data()) == pytest.approx(3 * 0.00525 + 2 * 0.0375)

    again = World(paths, replies(RECEIPT, RECEIPT))
    assert again.read("--continue") == 0
    assert again.gemini.calls == 2  # dev-94 and dev-95 only
    assert [a["status"] for a in again.data()["cases"][3]["attempts"]] == ["started", "read"]
    output = capsys.readouterr().out
    assert "interrupted; the bill ended as: read" in output
    assert "| Interrupted attempts (calls and cost unknown) | 1 |" in output


def test_an_interrupted_bill_counts_every_provider_in_the_chain(paths):
    world = World(paths, [CrashStep(RECEIPT)], claude=[])
    with pytest.raises(PowerCut):
        world.read()

    assert run_eval.spent_usd(world.data()) == pytest.approx(2 * 0.0375 + 2 * 0.005)


def test_ctrl_c_keeps_what_was_read(paths, capsys):
    world = World(paths, replies(*DEV_REPLIES))
    calls = []

    def stop_at_two(case, folder):
        calls.append(case["id"])
        if len(calls) == 2:
            raise KeyboardInterrupt
        return render_case(case, folder)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(run_eval, "render_case", stop_at_two)
        assert world.read() == 1

    assert world.statuses() == [("dev-91", "read")]
    assert "--continue" in capsys.readouterr().out


def test_a_locked_file_is_tried_again(paths, monkeypatch):
    real_replace, failures = run_eval.os.replace, [PermissionError(), PermissionError()]

    def replace(source, target):
        if failures:
            raise failures.pop()
        real_replace(source, target)

    monkeypatch.setattr(run_eval.os, "replace", replace)
    monkeypatch.setattr(run_eval.time, "sleep", lambda seconds: None)
    run_eval.save_data(paths.results / "x.json", {"ok": True})

    assert json.loads((paths.results / "x.json").read_text(encoding="utf-8")) == {"ok": True}
    assert [file.name for file in paths.results.iterdir()] == ["x.json"]


# --- status and --continue (AC5) ---


@pytest.mark.parametrize(("steps", "status"), [
    ([Hang(), Hang()], "no_reply"),
    ([Fail("auth_error")], "no_reply"),
    ([Fail("provider_error"), Fail("rate_limited")], "no_reply"),
    ([Fail("invalid_output", usage=Usage(2000, 8000)), Hang()], "failed"),
    # A reply without token counts is still a reply: never read it again.
    ([Fail("invalid_output"), Fail("rate_limited")], "failed"),
    ([Fail("blocked")], "failed"),
])
def test_failed_or_no_reply(paths, steps, status):
    world = World(paths, [*steps, *replies(*DEV_REPLIES[1:])])
    world.read()

    assert world.statuses()[0] == ("dev-91", status)
    assert len(world.statuses()) == (1 if status == "no_reply" else 5)  # no_reply stops the run


def test_continue_reads_only_what_has_no_answer(paths, capsys):
    first = World(paths, [*replies(DEV_REPLIES[0]), Fail("blocked"), *NO_ANSWER])
    assert first.read() == 1
    assert "no AI service replied for dev-93. Bills left: 3." in capsys.readouterr().out
    assert not (paths.results / "dev-run1.md").exists()

    second = World(paths, replies(RECEIPT, RECEIPT, RECEIPT))
    assert second.read("--continue") == 0

    assert second.gemini.calls == 3  # not dev-91 (read) and not dev-92 (failed)
    assert second.statuses() == [("dev-91", "read"), ("dev-92", "failed"), ("dev-93", "read"),
                                 ("dev-94", "read"), ("dev-95", "read")]
    assert [a["status"] for a in second.data()["cases"][2]["attempts"]] == ["no_reply", "read"]
    assert len(second.data()["runs"]) == 2
    assert "no reply (gemini rate_limited, gemini rate_limited); the bill ended as: read" in (
        capsys.readouterr().out)


def test_after_three_no_replies_the_bill_fails_and_the_run_goes_on(paths, capsys):
    assert World(paths, NO_ANSWER).read("--max-cost-usd", "1") == 1
    assert World(paths, NO_ANSWER).read("--continue", "--max-cost-usd", "1") == 1
    capsys.readouterr()

    third = World(paths, [*NO_ANSWER, *replies(*DEV_REPLIES[1:])])
    assert third.read("--continue", "--max-cost-usd", "1") == 0

    assert third.statuses()[0] == ("dev-91", "failed")
    assert [status for _, status in third.statuses()[1:]] == ["read"] * 4
    output = capsys.readouterr().out
    assert output.count("the bill ended as: failed") == 3
    assert "no result: all 99 fields count as not matching" in output


def test_an_interrupted_attempt_is_not_one_of_the_three(paths):
    with pytest.raises(PowerCut):
        World(paths, [CrashStep(RECEIPT)]).read("--max-cost-usd", "1")
    World(paths, NO_ANSWER).read("--continue", "--max-cost-usd", "1")
    third = World(paths, NO_ANSWER)
    third.read("--continue", "--max-cost-usd", "1")

    assert third.statuses() == [("dev-91", "no_reply")]


@pytest.mark.parametrize("change", ["commit", "model", "clean"])
def test_continue_needs_the_same_version(paths, capsys, change):
    World(paths, NO_ANSWER).read()
    before = (paths.results / "dev-run1.json").read_bytes()
    git = {"commit": {"commit": "b" * 40}, "clean": {"clean": False}}.get(change, {})
    world = World(paths, replies(*DEV_REPLIES), **git)
    if change == "model":
        world.gemini.model = "claude-haiku-5-5"

    assert world.read("--continue") == 2
    assert world.gemini.calls == 0
    assert (paths.results / "dev-run1.json").read_bytes() == before
    assert "started with something else" in capsys.readouterr().out


def test_continue_on_a_finished_file_reads_nothing(paths):
    World(paths, replies(*DEV_REPLIES)).read()
    world = World(paths, [])

    assert world.read("--continue") == 0
    assert world.gemini.calls == 0 and world.questions == []


# --- the cost limit (AC6) ---


def test_stops_before_the_limit_with_known_costs(paths, capsys):
    # Reserve $0.075 (2 tries at $0.0375). After 2 bills $0.0105 is spent, and
    # 0.0105 + 0.075 is over 0.085; after 1 bill 0.00525 + 0.075 still fits.
    world = World(paths, replies(*DEV_REPLIES))

    assert world.read("--max-cost-usd", "0.085") == 1
    assert world.gemini.calls == 2
    output = capsys.readouterr().out
    assert "Stopped: cost limit" in output and "Bills left: 3." in output


def test_unknown_costs_count_at_the_maximum(paths):
    # dev-91 times out once (unknown cost, counted as $0.0375), then is read.
    world = World(paths, [Hang(), *replies(*DEV_REPLIES)])
    world.read("--max-cost-usd", "0.085")

    assert world.gemini.calls == 2  # one bill: 0.0375 + 0.00525 + 0.075 is over the limit
    assert run_eval.spent_usd(world.data()) == pytest.approx(0.0375 + 0.00525)


def test_continue_counts_what_was_already_spent(paths, capsys):
    World(paths, replies(*DEV_REPLIES)).read("--max-cost-usd", "0.085")
    world = World(paths, replies(*DEV_REPLIES[2:]), answers=["y", "y"])

    assert world.read("--continue", "--max-cost-usd", "0.085") == 1
    assert world.gemini.calls == 0
    assert "Already counted: $0.0105" in capsys.readouterr().out
    assert world.read("--continue", "--max-cost-usd", "0.25") == 0  # a higher limit goes on


def test_the_worst_case_never_passes_the_limit(paths):
    # Every try uses 10,000 + 8,000 tokens and fails: the most a bill can cost.
    worst = Usage(10_000, 8_000)
    world = World(paths, [Fail("invalid_output", usage=worst)] * 10,
                  claude=[Fail("invalid_output", usage=worst)] * 10)
    world.read("--max-cost-usd", "0.2")

    known = sum(one["cost_usd"] for entry in world.data()["cases"]
                for attempt in entry["attempts"] for one in attempt["tries"])
    assert known == pytest.approx(2 * 0.085) and known <= 0.2


def test_a_limit_below_one_bill_is_refused_before_anything(paths, capsys):
    world = World(paths, [], claude=[])

    assert world.read("--max-cost-usd", "0.08") == 2
    assert "One bill can cost up to $0.0850" in capsys.readouterr().out
    assert world.questions == [] and not world.out.exists()


@pytest.mark.parametrize("value", ["nan", "inf", "0", "-1", "abc"])
def test_a_senseless_limit_is_refused(paths, value):
    with pytest.raises(SystemExit):
        World(paths).read("--max-cost-usd", value)


def test_expected_cost_and_reserve_double_on_1_january():
    header = {"providers": [{"name": "gemini", "model": "gemini-3.8-flash"}],
              "max_output_tokens": 8000}
    january = datetime(2027, 1, 2, tzinfo=timezone.utc)

    assert run_eval.expected_cost(header, 15, CHRISTMAS_EVE) == pytest.approx(0.0675)
    assert run_eval.expected_cost(header, 15, january) == pytest.approx(0.135)
    assert run_eval.case_reserve(header, january) == pytest.approx(0.15)


# --- refusals before the first call (AC4, 6) ---


@pytest.mark.parametrize("answer", ["n", "", "maybe"])
def test_anything_but_yes_starts_nothing(paths, capsys, answer):
    world = World(paths, replies(*DEV_REPLIES), answers=[answer])

    assert world.read() == 2
    assert world.gemini.calls == 0 and not world.out.exists()
    output = capsys.readouterr().out
    assert "Bills to read: 5 of 5." in output
    assert "Expected cost: about $0.02." in output and "Limit: $0.25." in output


def test_an_existing_file_is_never_overwritten(paths):
    world = World(paths, replies(*DEV_REPLIES))
    world.out.write_text("mine", encoding="utf-8")

    assert world.read() == 2
    assert world.out.read_text(encoding="utf-8") == "mine"
    assert world.chain_loads == 0


def test_a_changed_golden_set_is_refused(paths, capsys):
    paths.golden.write_text(json.dumps({"cases": CASES[:1]}), encoding="utf-8")
    world = World(paths, replies(*DEV_REPLIES))

    assert world.read() == 2
    assert "does not match eval/FROZEN.sha256" in capsys.readouterr().out
    assert world.chain_loads == 0 and not world.out.exists()


def test_a_run_without_a_key_is_refused(paths, capsys):
    world = World(paths)
    world.gemini = None

    assert world.read() == 2
    assert "No AI key" in capsys.readouterr().out and not world.out.exists()


@pytest.mark.parametrize("name", ["../dev-run1.json", "dev-run1.txt", "heldout-v1.json",
                                  "Heldout-x.json"])
def test_wrong_file_names_are_refused(paths, name):
    world = World(paths, replies(*DEV_REPLIES))

    assert world.read(out=paths.results / name) == 2
    assert world.chain_loads == 0


def test_continue_without_a_file_is_refused(paths):
    assert World(paths).read("--continue") == 2


def test_score_needs_no_key_and_no_ai_service(paths):
    path = write_results(paths, "dev-run1.json")
    world = World(paths)

    assert run_eval.main(["score", str(path)], world.env) == 0
    assert world.chain_loads == 0 and world.questions == []


# --- held-out mode (AC13), only with the made-up ho-91 to ho-93 ---

SENTENCE = "run held-out once"
HO_REPLIES = [json.dumps(perfect_reading(CASES[5])), RECEIPT, RECEIPT]


class HeldOutWorld(World):
    """A World where every held-out guard is satisfied, unless a test changes one."""

    def __init__(self, paths, gemini=(), answers=(SENTENCE,), **changes):
        super().__init__(paths, gemini, answers=answers, **{"tags": ("eval-v1",), **changes})

    @property
    def out(self):
        return self.paths.results / "heldout-v1.json"

    def read(self, *extra, tag="eval-v1", out=None):
        return super().read(*(["--tag", tag] if tag else []), *extra, split="heldout", out=out)


def assert_refused(world, capsys, text, *extra, **options):
    before = sorted(world.paths.results.iterdir())
    assert world.read(*extra, **options) == 2
    assert text in capsys.readouterr().out
    assert world.gemini.calls == 0 and world.chain_loads == 0
    assert sorted(world.paths.results.iterdir()) == before


def test_the_held_out_run(paths, capsys):
    world = HeldOutWorld(paths, replies(*HO_REPLIES))

    assert world.read() == 0

    assert world.statuses() == [("ho-91", "read"), ("ho-92", "read"), ("ho-93", "read")]
    assert SENTENCE in world.questions[0]
    assert "Held-out set: read once at tag eval-v1." in capsys.readouterr().out
    assert (paths.results / "heldout-v1.md").is_file()


def test_the_file_exists_before_the_first_held_out_call(paths):
    world = HeldOutWorld(paths, [CrashStep(RECEIPT)])
    with pytest.raises(PowerCut):
        world.read()

    assert world.data()["status"] == "started"


def test_held_out_needs_a_clean_tree(paths, capsys):
    assert_refused(HeldOutWorld(paths, clean=False), capsys, "not clean")


def test_held_out_needs_the_tag_on_head(paths, capsys):
    assert_refused(HeldOutWorld(paths, tags=("other",)), capsys, "does not have the tag eval-v1")
    assert_refused(HeldOutWorld(paths), capsys, "needs --tag", tag=None)


def test_held_out_refuses_a_second_run_under_any_name(paths, capsys):
    HeldOutWorld(paths, replies(*HO_REPLIES)).read()
    capsys.readouterr()

    assert_refused(HeldOutWorld(paths), capsys, "A held-out result file exists")
    assert_refused(HeldOutWorld(paths), capsys, "A held-out result file exists",
                   out=paths.results / "heldout-v2.json")


def test_held_out_refuses_a_run_that_is_only_in_git_history(paths, capsys):
    assert_refused(HeldOutWorld(paths, heldout_in_history=True), capsys, "git history")


def test_held_out_refuses_one_provider_and_other_file_names(paths, capsys):
    assert_refused(HeldOutWorld(paths), capsys, "for dev only", "--provider", "claude")
    assert_refused(HeldOutWorld(paths), capsys, "must be named",
                   out=paths.results / "final.json")


@pytest.mark.parametrize("answer", ["y", "yes", "run held-out"])
def test_held_out_needs_the_whole_sentence(paths, answer):
    world = HeldOutWorld(paths, replies(*HO_REPLIES), answers=[answer])

    assert world.read() == 2
    assert world.gemini.calls == 0 and not world.out.exists()


def test_a_stopped_held_out_run_shows_no_totals_and_can_go_on(paths, capsys):
    assert HeldOutWorld(paths, [*replies(HO_REPLIES[0]), *NO_ANSWER]).read() == 1
    output = capsys.readouterr().out
    assert output.rstrip().endswith("incomplete, 1 of 3 read")
    assert "Matching" not in output and not list(paths.results.glob("*.md"))

    # The history check is for a new run only: --continue still works.
    world = HeldOutWorld(paths, replies(RECEIPT, RECEIPT), answers=["y"], heldout_in_history=True)
    assert world.read("--continue") == 0
    assert world.gemini.calls == 2


@pytest.mark.parametrize(("git", "tag"), [
    ({"clean": False}, "eval-v1"),
    ({"commit": "b" * 40}, "eval-v1"),
    ({"tags": ("eval-v1", "eval-v2")}, "eval-v2"),
    ({"tags": ()}, "eval-v1"),
])
def test_held_out_continue_needs_the_same_tag_commit_and_a_clean_tree(paths, git, tag):
    HeldOutWorld(paths, NO_ANSWER).read()
    world = HeldOutWorld(paths, replies(*HO_REPLIES), answers=["y"], **git)

    assert world.read("--continue", tag=tag) == 2
    assert world.gemini.calls == 0


def test_dev_refuses_a_tag(paths):
    world = World(paths, replies(*DEV_REPLIES))

    assert world.read("--tag", "eval-v1") == 2
    assert world.chain_loads == 0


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


def test_git_history_remembers_a_held_out_result(tmp_path):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                        "-c", "commit.gpgsign=false", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    git("init")
    git("commit", "--allow-empty", "-m", "the measured code")
    git("tag", "eval-v1")
    assert not run_eval.read_git_state(tmp_path).heldout_in_history

    result = tmp_path / "eval" / "results" / "heldout-v1.json"
    result.parent.mkdir(parents=True)
    result.write_text("{}", encoding="utf-8")
    git("add", ".")
    git("commit", "-m", "the result")
    git("checkout", "eval-v1")

    # The file is gone from the folder, but not from the history.
    assert not result.exists()
    assert run_eval.read_git_state(tmp_path).heldout_in_history
