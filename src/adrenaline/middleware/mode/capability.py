"""Mode middleware: whether a call runs live is decided here, once, from its cost class."""

from adrenaline.kernel import modes
from adrenaline.kernel.factory import CapabilityUnavailableError, Engine
from adrenaline.kernel.pipeline import Call, Middleware


class ModeSwitch(Middleware):
    async def quote(self, call: Call) -> None:
        if not call.resuming:
            call.simulated = not modes.runs_live(call.cost, call.mode)
        _require_live(call)

    async def send(self, call: Call) -> None:
        _require_live(call)  # a resumed call is always live work


def _require_live(call: Call) -> None:
    live = call.resuming or not call.simulated
    if live and not call.work.live:
        raise CapabilityUnavailableError(
            f"{call.node} has no provider configured; run it in plan mode, or set the "
            "GCP project and bucket"
        )


def build(engine: Engine) -> ModeSwitch:
    return ModeSwitch()
