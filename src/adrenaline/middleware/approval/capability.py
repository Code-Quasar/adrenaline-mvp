"""Approval middleware: the confirmed amount must match the estimate and stay under the cap."""

from decimal import Decimal

from adrenaline.core import trace
from adrenaline.core.errors import ConflictError
from adrenaline.kernel.factory import Engine
from adrenaline.kernel.pipeline import Call, Middleware
from adrenaline.middleware.cost.capability import estimate_of


class SpendLimitError(ValueError):
    """The estimate is above what may be spent on one call."""


class Approval(Middleware):
    def __init__(self, cap_usd: Decimal) -> None:
        self.cap_usd = cap_usd

    async def start(self, call: Call) -> None:
        if call.simulated or call.resuming:
            return  # nothing will be billed, or it already was approved
        estimated = estimate_of(call).usd
        if call.confirmed != estimated:
            raise ConflictError(
                f"confirmed amount ${call.confirmed} no longer matches estimate ${estimated}"
            )
        if estimated > self.cap_usd:
            raise SpendLimitError(f"estimate ${estimated} exceeds the cap ${self.cap_usd}")
        trace.event("approval", "approved", status="ok", usd=estimated, cap=self.cap_usd)


def build(engine: Engine) -> Approval:
    return Approval(engine.settings.console_max_usd)
