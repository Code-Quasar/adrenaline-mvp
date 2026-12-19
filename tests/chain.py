"""The real middleware chain, built for tests on a test database and no provider."""

from decimal import Decimal
from typing import cast
from uuid import UUID

from adrenaline.core.actor import Actor
from adrenaline.kernel.contract import CostClass, MiddlewareManifest
from adrenaline.kernel.modes import Mode
from adrenaline.kernel.pipeline import Call, Middleware, Pipeline, Step, Work
from adrenaline.kernel.registry import Registry
from adrenaline.kernel.runner import Runner
from adrenaline.middleware.approval.capability import Approval
from adrenaline.middleware.cost.capability import CostMiddleware, PricingCatalog, estimate_of
from adrenaline.middleware.ledger.capability import AttemptRecorder, AttemptView, Ledger
from adrenaline.middleware.mode.capability import ModeSwitch
from adrenaline.middleware.quality.capability import QualityCheck
from adrenaline.middleware.scope.capability import Scope
from adrenaline.platform.catalog.capability import ModelCatalog
from adrenaline.platform.db.session import SessionFactory


class Chain:
    def __init__(self, sessions: SessionFactory, *, cap_usd: Decimal = Decimal("2.00")) -> None:
        self.recorder = AttemptRecorder(sessions)
        self.cost = CostMiddleware(PricingCatalog.load(ModelCatalog.load()))
        built: dict[str, Middleware] = {
            "middleware.scope": Scope(),
            "middleware.mode": ModeSwitch(),
            "middleware.cost": self.cost,
            "middleware.approval": Approval(cap_usd),
            "middleware.ledger": Ledger(self.recorder),
            "middleware.quality": QualityCheck(),
        }
        registry = Registry.discover()
        self.pipeline = Pipeline(
            [
                Step(node, cast(MiddlewareManifest, registry.get(node).manifest), middleware)
                for node, middleware in built.items()
            ]
        )
        self.runner = Runner(self.pipeline, registry)

    async def start(
        self,
        work: Work,
        actor: Actor,
        brief: object,
        *,
        node: str = "make.test",
        mode: Mode = Mode.PRODUCE,
        background: bool = False,
        cost: CostClass = CostClass.PAID,
    ) -> Call:
        """Quote, approve the exact estimate, and record the attempt."""
        call = await self.runner.quote(work, actor, brief, mode=mode, node=node, cost=cost)
        call.confirmed = estimate_of(call).usd
        call.background = background
        await self.runner.start(call)
        return call

    async def run(self, call: Call) -> AttemptView:
        await self.runner.run(call)
        return await self.view(call)

    async def resume(self, work: Work, actor: Actor, attempt_id: UUID) -> AttemptView:
        call = self.runner.resuming(work, actor, attempt_id, node="make.test", cost=CostClass.PAID)
        await self.runner.run(call)
        return await self.recorder.view(actor, attempt_id)

    async def view(self, call: Call) -> AttemptView:
        if call.attempt_id is None:
            raise AssertionError("the call was never started")
        return await self.recorder.view(call.actor, call.attempt_id)
