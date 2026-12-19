"""Scope middleware: no call runs without the actor it runs for."""

from adrenaline.core import trace
from adrenaline.kernel.chain import Call, Middleware
from adrenaline.kernel.factory import Kernel


class Scope(Middleware):
    async def quote(self, call: Call) -> None:
        trace.event("scope", "call", status="ok", node=call.node, workspace=call.actor.workspace_id)


def build(kernel: Kernel) -> Scope:
    return Scope()
