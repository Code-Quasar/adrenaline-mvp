import asyncio
from dataclasses import dataclass
from decimal import Decimal
from typing import cast
from uuid import uuid4

import pytest

from adrenaline.core.actor import Actor, Role, UserId, WorkspaceId
from adrenaline.decide.layer import DecideLayer
from adrenaline.kernel.chain import Call, Chain, Link, Middleware, Outcome, OutcomeStatus, Work
from adrenaline.kernel.contract import CostClass, MiddlewareManifest
from adrenaline.kernel.layer import (
    BudgetExceededError,
    Engine,
    Layer,
    Run,
    StepFailedError,
)
from adrenaline.kernel.modes import Mode
from adrenaline.kernel.registry import Registry
from adrenaline.kernel.runner import Runner
from adrenaline.kernel.step import Step
from adrenaline.kernel.testing import offline_kernel
from adrenaline.make.layer import MakeLayer
from adrenaline.plan.handoff import ProductionPlan
from adrenaline.understand.handoff import Understanding
from adrenaline.understand.layer import Material, UnderstandLayer

ACTOR = Actor(UserId(uuid4()), WorkspaceId(uuid4()), Role.OWNER)


@dataclass(frozen=True)
class Job:
    name: str
    usd: Decimal = Decimal(0)
    fails: bool = False


class Priced:
    def __init__(self, usd: Decimal) -> None:
        self.usd = usd


class Pricing(Middleware):
    """Stands in for cost and mode: prices each job at its own `usd`, simulates in plan mode."""

    async def quote(self, call: Call) -> None:
        call.estimate = Priced(cast(Job, call.brief).usd)
        call.simulated = call.mode is Mode.PLAN

    async def start(self, call: Call) -> None:
        call.attempt_id = uuid4()  # what the ledger would record


class Echo(Step[Job, str]):
    """Records when each job starts and ends, so tests can see what ran together."""

    def __init__(self, log: list[str]) -> None:
        self.log = log

    def quote(self, brief: Job) -> Job:
        return brief

    async def perform(self, call: Call) -> Outcome:
        job = cast(Job, call.brief)
        self.log.append(f"start {job.name}")
        await asyncio.sleep(0.01)
        self.log.append(f"end {job.name}")
        if job.fails:
            return Outcome(OutcomeStatus.FAILED, message="boom")
        return Outcome(OutcomeStatus.SUCCEEDED, value=job.name.upper())

    def placeholder(self, call: Call) -> str:
        return f"simulated {cast(Job, call.brief).name}"


class TestRunner(Runner):
    """Every test step is the paid node make.test."""

    __test__ = False

    def node_of(self, step: Work) -> str:
        return "make.test"

    def cost_of(self, node: str) -> CostClass:
        return CostClass.PAID


def run(mode: Mode = Mode.PRODUCE, budget: str = "1.00") -> Run:
    manifest = MiddlewareManifest(
        title="pricing", summary="pricing", order=40, applies=(CostClass.PAID,)
    )
    chain = Chain([Link("middleware.pricing", manifest, Pricing())])
    runner = TestRunner(chain, Registry.discover())
    return Run(runner, ACTOR, mode, budget_usd=Decimal(budget))


async def test_independent_steps_run_together_and_keep_their_order() -> None:
    log: list[str] = []
    step = Echo(log)
    the_run = run()
    made = await the_run.steps([(step, Job("a", Decimal("0.2"))), (step, Job("b", Decimal("0.3")))])
    assert made == ["A", "B"]
    assert log[:2] == ["start a", "start b"]  # both started before either ended
    assert the_run.committed_usd == Decimal("0.5")
    assert [ran.node for ran in the_run.ran] == ["make.test", "make.test"]


async def test_nothing_starts_when_the_steps_are_over_budget() -> None:
    log: list[str] = []
    step = Echo(log)
    the_run = run(budget="0.40")
    with pytest.raises(BudgetExceededError, match="over the run's budget"):
        await the_run.steps([(step, Job("a", Decimal("0.2"))), (step, Job("b", Decimal("0.3")))])
    assert log == []
    assert the_run.committed_usd == 0


async def test_the_budget_counts_what_earlier_steps_committed() -> None:
    step = Echo([])
    the_run = run(budget="0.50")
    await the_run.step(step, Job("a", Decimal("0.3")))
    with pytest.raises(BudgetExceededError):
        await the_run.step(step, Job("b", Decimal("0.3")))


async def test_simulated_steps_spend_nothing_of_the_budget() -> None:
    log: list[str] = []
    the_run = run(Mode.PLAN, budget="0")
    made = await the_run.step(Echo(log), Job("a", Decimal("5")))
    assert made == "simulated a"
    assert log == []
    assert the_run.committed_usd == 0
    assert the_run.ran[0].simulated
    assert the_run.ran[0].estimate_usd == Decimal("5")


async def test_a_failed_step_stops_the_layer() -> None:
    the_run = run()
    with pytest.raises(StepFailedError, match=r"make\.test failed: boom"):
        await the_run.step(Echo([]), Job("a", fails=True))
    assert the_run.ran[0].status is OutcomeStatus.FAILED


class Upper(Layer[str, str]):
    branch = "first"

    async def run(self, run: Run, given: str) -> str:
        return given.upper()


class Exclaim(Layer[str, str]):
    branch = "second"

    async def run(self, run: Run, given: str) -> str:
        return given + "!"


async def test_the_engine_hands_each_layer_on_to_the_next() -> None:
    engine = Engine([("first", Upper()), ("second", Exclaim()), ("third", None)])
    assert await engine.run(run(), "hi", start="first", stop="second") == "HI!"
    assert await engine.run(run(), "hi", start="second") == "hi!"
    with pytest.raises(LookupError, match="third branch has no layer yet"):
        await engine.run(run(), "hi", start="first", stop="third")
    with pytest.raises(ValueError, match="comes before"):
        await engine.run(run(), "hi", start="second", stop="first")


def test_a_layer_says_what_it_takes_and_hands_on() -> None:
    assert UnderstandLayer.given_type() is Material
    assert UnderstandLayer.hands_on_type() is Understanding
    assert MakeLayer.given_type() is ProductionPlan
    assert MakeLayer.hands_on_type().__name__ == "Production"


def test_the_kernel_engine_has_the_five_branches_and_the_layers_built_so_far() -> None:
    engine = offline_kernel().engine
    assert engine.branches == ["understand", "decide", "plan", "make", "evaluate"]
    assert isinstance(engine.layer("understand"), UnderstandLayer)
    assert isinstance(engine.layer("make"), MakeLayer)
    assert isinstance(engine.layer("decide"), DecideLayer)
    with pytest.raises(LookupError):
        engine.layer("evaluate")
