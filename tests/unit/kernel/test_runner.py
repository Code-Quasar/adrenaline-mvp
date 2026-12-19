from typing import Any, cast
from uuid import uuid4

import pytest

from adrenaline.core.actor import Actor
from adrenaline.kernel.contract import CostClass
from adrenaline.kernel.modes import Mode
from adrenaline.kernel.pipeline import Pipeline, Work
from adrenaline.kernel.registry import Registry
from adrenaline.kernel.runner import Runner
from adrenaline.make.image.capability import ImageStep
from adrenaline.make.video.capability import VideoStep
from adrenaline.understand.product.capability import ProductStep

ACTOR = cast(Actor, None)


@pytest.fixture(scope="module")
def runner() -> Runner:
    return Runner(Pipeline([]), Registry.discover())


def unbuilt[T](kind: type[T]) -> T:
    """A step instance that was never built: the runner only reads its class."""
    return object.__new__(kind)


@pytest.mark.parametrize(
    ("kind", "node", "cost"),
    [
        (ImageStep, "make.image", CostClass.PAID),
        (VideoStep, "make.video", CostClass.PAID),
        (ProductStep, "understand.product", CostClass.REASONING),
    ],
)
def test_a_step_runs_as_its_folder_node_at_its_manifest_cost(
    runner: Runner, kind: type[Any], node: str, cost: CostClass
) -> None:
    call = runner.call(unbuilt(kind), ACTOR, "brief", mode=Mode.PLAN)
    assert (call.node, call.cost, call.mode, call.brief) == (node, cost, Mode.PLAN, "brief")


class Loose:
    """Work that lives outside any node, like a test double."""


def test_work_outside_a_node_must_name_it(runner: Runner) -> None:
    loose = cast(Work, Loose())
    with pytest.raises(ValueError, match="name its node"):
        runner.call(loose, ACTOR, None)
    call = runner.call(loose, ACTOR, None, node="make.test", cost=CostClass.FREE)
    assert (call.node, call.cost) == ("make.test", CostClass.FREE)


def test_resuming_picks_up_the_recorded_attempt(runner: Runner) -> None:
    attempt_id = uuid4()
    call = runner.resuming(unbuilt(VideoStep), ACTOR, attempt_id)
    assert call.resuming
    assert call.attempt_id == attempt_id
    assert call.mode is Mode.PRODUCE
    assert call.node == "make.video"
