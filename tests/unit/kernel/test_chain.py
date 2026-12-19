"""The middleware chain: passes run in order, the work runs once, errors reach finish."""

from typing import Any
from uuid import uuid4

from adrenaline.core.actor import Actor, Role
from adrenaline.core.ids import UserId, WorkspaceId
from adrenaline.kernel.chain import Call, Chain, Link, Middleware, Outcome, OutcomeStatus
from adrenaline.kernel.contract import CostClass, MiddlewareManifest


class Work:
    live = True

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.ran: list[str] = []

    def quote(self, brief: Any) -> Any:
        return brief

    async def send(self, call: Call) -> Outcome:
        self.ran.append("send")
        if self.error:
            raise self.error
        return Outcome(OutcomeStatus.SUCCEEDED)

    async def simulate(self, call: Call) -> Outcome:
        self.ran.append("simulate")
        return Outcome(OutcomeStatus.SUCCEEDED)

    async def resume(self, call: Call) -> Outcome:
        self.ran.append("resume")
        return Outcome(OutcomeStatus.UNCHANGED)

    def expect(self, call: Call) -> Any:
        return None


class Recorder(Middleware):
    def __init__(self, name: str, log: list[str]) -> None:
        self.name = name
        self.log = log

    async def quote(self, call: Call) -> None:
        self.log.append(f"{self.name}.quote")

    async def start(self, call: Call) -> None:
        self.log.append(f"{self.name}.start")

    async def send(self, call: Call) -> None:
        self.log.append(f"{self.name}.send")

    async def finish(self, call: Call, outcome: Outcome) -> None:
        self.log.append(f"{self.name}.finish:{outcome.status}")


def build_chain(log: list[str]) -> Chain:
    def step(name: str, order: int, applies: tuple[CostClass, ...]) -> Link:
        manifest = MiddlewareManifest(title=name, summary=name, order=order, applies=applies)
        return Link(f"middleware.{name}", manifest, Recorder(name, log))

    return Chain(
        [
            step("ledger", 70, (CostClass.PAID,)),
            step("scope", 10, tuple(CostClass)),
        ]
    )


def call(work: Work, cost: CostClass = CostClass.PAID, *, simulated: bool = False) -> Call:
    actor = Actor(UserId(uuid4()), WorkspaceId(uuid4()), Role.OWNER)
    return Call("make.test", work, actor, cost, simulated=simulated)


async def test_passes_run_in_order_and_finish_unwinds() -> None:
    log: list[str] = []
    work = Work()
    the_call = call(work)
    chain = build_chain(log)
    await chain.start(the_call)
    outcome = await chain.run(the_call)
    assert outcome.status is OutcomeStatus.SUCCEEDED
    assert work.ran == ["send"]
    assert log == [
        "scope.quote",
        "ledger.quote",
        "scope.start",
        "ledger.start",
        "scope.send",
        "ledger.send",
        "ledger.finish:succeeded",
        "scope.finish:succeeded",
    ]


async def test_a_middleware_wraps_only_the_cost_classes_it_applies_to() -> None:
    log: list[str] = []
    await build_chain(log).quote(call(Work(), CostClass.FREE))
    assert log == ["scope.quote"]


async def test_a_simulated_call_never_sends() -> None:
    work = Work()
    outcome = await build_chain([]).run(call(work, simulated=True))
    assert outcome.status is OutcomeStatus.SUCCEEDED
    assert work.ran == ["simulate"]


async def test_an_error_in_the_work_reaches_every_finish() -> None:
    log: list[str] = []
    boom = RuntimeError("lost connection")
    outcome = await build_chain(log).run(call(Work(error=boom)))
    assert outcome.status is OutcomeStatus.ERROR
    assert outcome.error is boom
    assert log[-2:] == ["ledger.finish:error", "scope.finish:error"]
