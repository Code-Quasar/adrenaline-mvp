"""The engine trace: runs, attachment, timing, safety of details."""

from collections.abc import Generator
from decimal import Decimal
from uuid import uuid4

import pytest

from adrenaline.core import trace
from adrenaline.core.logging import MASK, Redactor
from adrenaline.core.trace import TraceEvent


class Collect:
    def __init__(self) -> None:
        self.events: list[TraceEvent] = []

    def emit(self, event: TraceEvent) -> None:
        self.events.append(event)


@pytest.fixture
def sink() -> Generator[Collect]:
    collect = Collect()
    trace.add_sink(collect)
    yield collect
    trace.remove_sink(collect)
    trace.configure(Redactor())


def test_events_wait_for_their_attempt_then_carry_its_id(sink: Collect) -> None:
    attempt_id = uuid4()
    with trace.run():
        trace.event("compiler", "compiled")
        assert sink.events == []  # no attempt yet
        trace.attach(attempt_id)
        trace.event("attempt", "accepted")
    assert [(e.layer, e.attempt_id) for e in sink.events] == [
        ("compiler", attempt_id),
        ("attempt", attempt_id),
    ]


def test_events_outside_a_run_only_go_to_the_log(sink: Collect) -> None:
    trace.event("pricing", "cost")
    assert sink.events == []


def test_steps_are_timed_and_failures_recorded(sink: Collect) -> None:
    with trace.run(uuid4()):
        with trace.step("google", "poll", job_id="v1") as out:
            out["status"] = "running"
        with pytest.raises(RuntimeError), trace.step("google", "submit"):
            raise RuntimeError("boom")
    start, ok, _, failed = sink.events
    assert (start.status, ok.status, failed.status) == ("start", "ok", "error")
    assert ok.duration_ms is not None
    assert ok.details == {"status": "running"}
    assert failed.details["error"] == "RuntimeError: boom"


def test_details_are_json_safe_capped_and_redacted(sink: Collect) -> None:
    trace.configure(Redactor(["very-secret-value"]))
    with trace.run(uuid4()):
        trace.event(
            "google",
            "submit",
            usd=Decimal("0.42"),
            image=b"\x89PNG....",
            header="Authorization: Bearer abc.def",
            note="token very-secret-value",
            prompt="x" * (trace.MAX_STRING + 10),
        )
    details = sink.events[0].details
    assert details["usd"] == "0.42"
    assert details["image"] == "<8 bytes>"
    assert MASK in details["header"]
    assert "abc.def" not in details["header"]
    assert details["note"] == f"token {MASK}"
    assert len(details["prompt"]) == trace.MAX_STRING + 1


def test_a_broken_sink_never_breaks_the_engine(sink: Collect) -> None:
    class Broken:
        def emit(self, event: TraceEvent) -> None:
            raise OSError("disk full")

    broken = Broken()
    trace.add_sink(broken)
    try:
        with trace.run(uuid4()):
            trace.event("store", "save file")
    finally:
        trace.remove_sink(broken)
    assert len(sink.events) == 1
