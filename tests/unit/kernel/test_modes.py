"""Run modes decide what may really run."""

import asyncio

import pytest

from adrenaline.kernel import modes
from adrenaline.kernel.contract import CostClass
from adrenaline.kernel.modes import Mode


@pytest.mark.parametrize(
    ("mode", "free", "reasoning", "paid"),
    [
        (Mode.PLAN, True, False, False),
        (Mode.PREVIEW, True, True, False),
        (Mode.PRODUCE, True, True, True),
    ],
)
def test_what_each_mode_runs(mode: Mode, free: bool, reasoning: bool, paid: bool) -> None:
    assert modes.runs_live(CostClass.FREE, mode) is free
    assert modes.runs_live(CostClass.REASONING, mode) is reasoning
    assert modes.runs_live(CostClass.PAID, mode) is paid


async def test_the_mode_reaches_tasks_started_inside_it() -> None:
    assert modes.current() is Mode.PRODUCE

    async def seen() -> Mode:
        return modes.current()

    with modes.use(Mode.PLAN):
        task = asyncio.create_task(seen())
    assert await task is Mode.PLAN
    assert modes.current() is Mode.PRODUCE
