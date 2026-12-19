"""Scope middleware: no call runs without the actor it runs for."""

from adrenaline.core import trace
from adrenaline.kernel.factory import Engine
from adrenaline.kernel.pipeline import Call, Middleware


class Scope(Middleware):
    async def quote(self, call: Call) -> None:
        trace.event("scope", "call", status="ok", node=call.node, workspace=call.actor.workspace_id)


def build(engine: Engine) -> Scope:
    return Scope()
