"""Run modes: what may really run, by cost class.

    plan      free work runs; reasoning and paid work are simulated     $0
    preview   free and reasoning work run; paid work is simulated       cents
    produce   everything runs                                           full price

The mode is set around a run with `use(...)`. The mode middleware decides,
per call, whether the work runs live; the ledger records that on the attempt,
so a simulated attempt is never sent: not later, not on resume, not by
another process.
"""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from enum import StrEnum

from adrenaline.kernel.contract import CostClass


class Mode(StrEnum):
    PLAN = "plan"
    PREVIEW = "preview"
    PRODUCE = "produce"


_LIVE: dict[Mode, frozenset[CostClass]] = {
    Mode.PLAN: frozenset({CostClass.FREE}),
    Mode.PREVIEW: frozenset({CostClass.FREE, CostClass.REASONING}),
    Mode.PRODUCE: frozenset(CostClass),
}
_current: ContextVar[Mode] = ContextVar("adrenaline_mode", default=Mode.PRODUCE)


def current() -> Mode:
    return _current.get()


def runs_live(cost: CostClass, mode: Mode | None = None) -> bool:
    return cost in _LIVE[mode or current()]


@contextmanager
def use(mode: Mode) -> Generator[None]:
    """Run the enclosed work, and the tasks it starts, in `mode`."""
    token = _current.set(mode)
    try:
        yield
    finally:
        _current.reset(token)
