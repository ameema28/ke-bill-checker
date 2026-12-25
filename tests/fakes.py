"""Stand-ins used by the extraction tests: a fake clock, scripted providers and a
log store whose database can be made to fail. Nothing here touches the network.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

from app.services.providers.base import ProviderFailure, ProviderReply, Usage
from app.services.usage_log import InMemoryLogStore, LogStoreUnavailable

REPO_ROOT = Path(__file__).resolve().parents[1]
CHRISTMAS_EVE = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)


def golden_case(case_id: str) -> dict:
    golden = json.loads((REPO_ROOT / "eval" / "golden_set_v1.json").read_text(encoding="utf-8"))
    return next(case for case in golden["cases"] if case["id"] == case_id)


def ke_bill_reply(case_id: str = "dev-01") -> str:
    """A correct AI reply for a dev case, as JSON text."""
    case = golden_case(case_id)
    return json.dumps({"document_type": case["document"]["type"], "bill": case["bill"]})


GOOD_USAGE = Usage(input_tokens=2_000, output_tokens=1_000)


class FakeClock:
    """time.monotonic + asyncio.sleep stand-ins: time moves only when told to."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class Ok:
    """Script step: reply with this text after `takes` seconds."""

    def __init__(self, text=None, takes=1.0, usage=GOOD_USAGE):
        self.text = text if text is not None else ke_bill_reply()
        self.takes = takes
        self.usage = usage


class Fail:
    """Script step: fail with this outcome after `takes` seconds."""

    def __init__(self, outcome, takes=1.0, usage=None, key_problem=False, detail="status=x"):
        self.outcome = outcome
        self.takes = takes
        self.usage = usage
        self.key_problem = key_problem
        self.detail = detail


class Hang:
    """Script step: use up the whole try timeout, then time out."""


class Crash:
    """Script step: raise an unexpected exception (a bug)."""


class FakeProvider:
    """A provider that follows a script, one step per call, and records each call."""

    def __init__(self, name, script, clock, model=None):
        self.name = name
        self.model = model or {"gemini": "gemini-3.8-flash", "claude": "claude-haiku-5-5"}[name]
        self.script = list(script)
        self.clock = clock
        self.timeouts = []  # timeout_s given to each call

    async def call(self, data, file_type, timeout_s):
        self.timeouts.append(timeout_s)
        step = self.script.pop(0)
        if isinstance(step, Hang):
            self.clock.now += timeout_s
            raise TimeoutError
        if isinstance(step, Crash):
            raise RuntimeError("PRIVATE-BUG-DETAIL")
        self.clock.now += step.takes
        if isinstance(step, Fail):
            raise ProviderFailure(step.outcome, step.detail, step.usage, step.key_problem)
        return ProviderReply(text=step.text, usage=step.usage)

    @property
    def calls(self):
        return len(self.timeouts)


class FakeLogStore(InMemoryLogStore):
    """InMemoryLogStore whose 'database' can be made to fail."""

    def __init__(self, *args, fail_reserve_at=None, fail_finish=False, **kwargs):
        kwargs.setdefault("now", lambda: CHRISTMAS_EVE)
        super().__init__(*args, **kwargs)
        self.fail_reserve_at = fail_reserve_at  # 1 = the first reserve fails
        self.fail_finish = fail_finish
        self.reserve_calls = 0

    def reserve(self, provider, model):
        self.reserve_calls += 1
        if self.fail_reserve_at == self.reserve_calls:
            raise LogStoreUnavailable("database down")
        return super().reserve(provider, model)

    def finish(self, row_id, **values):
        if self.fail_finish:
            raise ConnectionError("database went away")
        super().finish(row_id, **values)
