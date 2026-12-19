"""The one way to run a step through the middleware chain.

A caller (a layer, the console, the lab, a test) hands the runner a step, who
asks, and a brief. The runner works out the rest: the step's node from the
folder its class lives in, its cost class from that node's manifest, the run
mode from the context. Then it quotes, starts and runs the call, or picks a
recorded attempt back up.
"""

from decimal import Decimal
from uuid import UUID

from adrenaline.core.actor import Actor
from adrenaline.kernel.chain import Call, Chain, Outcome, Work
from adrenaline.kernel.contract import CapabilityManifest, CostClass
from adrenaline.kernel.modes import Mode, current
from adrenaline.kernel.registry import Registry


class Runner:
    def __init__(self, chain: Chain, registry: Registry) -> None:
        self.chain = chain
        self._registry = registry

    def node_of(self, step: Work) -> str:
        """A step's node is its folder: a step in `make/image/capability.py` is `make.image`."""
        parts = type(step).__module__.split(".")
        if parts[0] == "adrenaline" and parts[-1] == "capability":
            node = ".".join(parts[1:-1])
            if node in self._registry.nodes:
                return node
        raise ValueError(f"{type(step).__name__} is not a node's capability; name its node")

    def cost_of(self, node: str) -> CostClass:
        manifest = self._registry.get(node).manifest
        if not isinstance(manifest, CapabilityManifest):
            raise ValueError(f"{node} is not a capability, so it runs no work")
        return manifest.cost

    def call(
        self,
        step: Work,
        actor: Actor,
        brief: object,
        *,
        mode: Mode | None = None,
        confirmed: Decimal | None = None,
        background: bool = False,
        node: str | None = None,
        cost: CostClass | None = None,
    ) -> Call:
        """A call for this step, not yet quoted. `node` and `cost` only for steps outside a node."""
        node = node or self.node_of(step)
        return Call(
            node,
            step,
            actor,
            cost or self.cost_of(node),
            mode=mode or current(),
            brief=brief,
            confirmed=confirmed,
            background=background,
        )

    async def quote(
        self,
        step: Work,
        actor: Actor,
        brief: object,
        *,
        mode: Mode | None = None,
        node: str | None = None,
        cost: CostClass | None = None,
    ) -> Call:
        """Price a brief. Nothing is recorded or sent."""
        call = self.call(step, actor, brief, mode=mode, node=node, cost=cost)
        return await self.chain.quote(call)

    async def start(self, call: Call) -> UUID | None:
        """Approve and record the attempt; returns its id. Quotes first if needed.

        Free work is not recorded in the ledger, so it has no attempt id: None.
        """
        await self.chain.start(call)
        if call.attempt_id is None and call.cost is not CostClass.FREE:
            raise RuntimeError("the ledger did not record the attempt")
        return call.attempt_id

    async def run(self, call: Call) -> Outcome:
        """Send the work, or simulate it in plan mode, or resume it. Middleware wraps each."""
        return await self.chain.run(call)

    def resuming(
        self,
        step: Work,
        actor: Actor,
        attempt_id: UUID,
        *,
        node: str | None = None,
        cost: CostClass | None = None,
    ) -> Call:
        """A call that picks a recorded attempt back up. Resuming never sends anew."""
        call = self.call(step, actor, None, mode=Mode.PRODUCE, node=node, cost=cost)
        call.attempt_id = attempt_id
        call.resuming = True
        return call
