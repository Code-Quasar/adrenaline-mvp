"""Layers and the engine: steps make a layer, layers in order make the engine.

The engine is the five branches, Understand, Decide, Plan, Make and Evaluate.
Each branch is a `Layer`: it takes what the branch before it handed on, runs
its own steps, and builds its handoff (`Understanding`, `Decision`, ...). A
branch defines its layer in `<branch>/layer.py` with a `build(kernel)`
factory, next to the `handoff.py` it hands on.

Every step a layer runs goes through one `Run`: one merchant, one mode, one
budget. The run quotes each step through the middleware chain, refuses what
would go over the budget before anything is started, runs the steps, and
keeps what each one did. Steps that do not depend on each other are run
together (`Run.steps`).
"""

import asyncio
import importlib
import importlib.util
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, ClassVar, cast
from uuid import UUID

from adrenaline.core import trace
from adrenaline.core.actor import Actor
from adrenaline.kernel.chain import Call, OutcomeStatus
from adrenaline.kernel.contract import Area
from adrenaline.kernel.modes import Mode
from adrenaline.kernel.registry import Registry
from adrenaline.kernel.runner import Runner
from adrenaline.kernel.step import Step, type_arguments

# The module in a branch folder that defines the branch's layer.
LAYER = "layer"


class BudgetExceededError(Exception):
    """The steps would cost more than the run may spend. Nothing was started."""


class StepFailedError(Exception):
    """A step ended without the result its layer needs."""

    def __init__(self, node: str, status: OutcomeStatus, message: str | None) -> None:
        super().__init__(f"{node} {status}: {message or 'no result'}")
        self.node = node
        self.status = status


@dataclass(frozen=True, slots=True)
class Ran:
    """What one step did in a run, for the report and the retry."""

    node: str
    attempt_id: UUID | None
    status: OutcomeStatus
    simulated: bool
    estimate_usd: Decimal


@dataclass(slots=True)
class Quoted[R]:
    """A step priced and ready to start; `usd` is what it will spend (0 when simulated)."""

    step: Step[Any, R]
    call: Call
    usd: Decimal

    @property
    def estimate_usd(self) -> Decimal:
        """What it would cost if sent, even when this run simulates it."""
        return _usd(self.call)


@dataclass(slots=True)
class Run:
    """One run of the engine: who it is for, in which mode, and what it may spend."""

    runner: Runner
    actor: Actor
    mode: Mode
    budget_usd: Decimal = Decimal(0)
    ran: list[Ran] = field(default_factory=list[Ran])
    committed_usd: Decimal = Decimal(0)

    async def quote[B, R](self, step: Step[B, R], brief: B) -> Quoted[R]:
        call = await self.runner.quote(step, self.actor, brief, mode=self.mode)
        usd = Decimal(0) if call.simulated else _usd(call)
        return Quoted(step, call, usd)

    async def perform[R](self, quoted: Quoted[R]) -> R:
        """Start the quoted step, within the budget, run it and return its result."""
        self.reserve([quoted])
        return await self.send(quoted)

    async def step[B, R](self, step: Step[B, R], brief: B) -> R:
        return await self.perform(await self.quote(step, brief))

    async def steps[R](self, work: Sequence[tuple[Step[Any, R], Any]]) -> list[R]:
        """Run independent steps together. All are priced first; none starts over budget."""
        quoted = [await self.quote(step, brief) for step, brief in work]
        self.reserve(quoted)
        return list(await asyncio.gather(*(self.send(q) for q in quoted)))

    def reserve(self, quoted: Sequence[Quoted[Any]]) -> None:
        """Commit these steps' spend, or refuse them all if it would go over the budget."""
        total = sum((q.usd for q in quoted), Decimal(0))
        if self.committed_usd + total > self.budget_usd:
            raise BudgetExceededError(
                f"these steps are estimated at ${total}; with ${self.committed_usd} already "
                f"committed that is over the run's budget of ${self.budget_usd}"
            )
        self.committed_usd += total

    async def send[R](self, quoted: Quoted[R]) -> R:
        """Start and run a step already reserved; returns its result."""
        call = quoted.call
        call.confirmed = _usd(call)
        await self.runner.start(call)
        outcome = await self.runner.run(call)
        self.ran.append(Ran(call.node, call.attempt_id, outcome.status, call.simulated, _usd(call)))
        if outcome.status is not OutcomeStatus.SUCCEEDED or outcome.value is None:
            raise StepFailedError(call.node, outcome.status, outcome.message)
        return cast(R, outcome.value)


class Layer[In, Out](ABC):
    """One branch of the engine: what it is given in, its handoff out."""

    branch: ClassVar[str]

    @abstractmethod
    async def run(self, run: Run, given: In) -> Out:
        """Run the branch's steps and build its handoff."""

    @classmethod
    def given_type(cls) -> Any:
        return type_arguments(cls, Layer)[0]

    @classmethod
    def hands_on_type(cls) -> Any:
        return type_arguments(cls, Layer)[1]


class Engine:
    """The branches, in order. A branch without a layer yet stops a run that needs it."""

    def __init__(self, layers: Sequence[tuple[str, Layer[Any, Any] | None]]) -> None:
        self._order = [branch for branch, _ in layers]
        self._layers = {branch: layer for branch, layer in layers if layer is not None}

    @classmethod
    def of(cls, kernel: object, registry: Registry) -> Engine:
        """Every feature branch, top to bottom, with the layer its `layer.py` builds."""
        layers: list[tuple[str, Layer[Any, Any] | None]] = []
        for node in registry.layers():
            if registry.area(node.id) is not Area.FEATURE:
                continue
            layers.append((node.id, _build_layer(node.id, kernel)))
        return cls(layers)

    @property
    def branches(self) -> list[str]:
        return list(self._order)

    def layer(self, branch: str) -> Layer[Any, Any]:
        if branch not in self._order:
            raise KeyError(f"{branch} is not a branch of the engine")
        layer = self._layers.get(branch)
        if layer is None:
            raise LookupError(f"the {branch} branch has no layer yet")
        return layer

    async def run(self, run: Run, given: Any, *, start: str, stop: str | None = None) -> Any:
        """Run the branches from `start` to `stop`, each handing on to the next."""
        first = self._order.index(start)
        last = self._order.index(stop or start)
        if last < first:
            raise ValueError(f"{stop} comes before {start}")
        handoff = given
        for branch in self._order[first : last + 1]:
            layer = self.layer(branch)
            with trace.step("engine", branch, mode=str(run.mode)):
                handoff = await layer.run(run, handoff)
        return handoff


def _build_layer(branch: str, kernel: object) -> Layer[Any, Any] | None:
    name = f"adrenaline.{branch}.{LAYER}"
    if importlib.util.find_spec(name) is None:
        return None
    layer = importlib.import_module(name).build(kernel)
    if not isinstance(layer, Layer):
        raise TypeError(f"{name}.build returned a {type(layer).__name__}, not a Layer")
    return cast(Layer[Any, Any], layer)


def _usd(call: Call) -> Decimal:
    """The call's priced estimate, or 0 for work the cost middleware does not price."""
    return cast(Decimal, getattr(call.estimate, "usd", Decimal(0)))
