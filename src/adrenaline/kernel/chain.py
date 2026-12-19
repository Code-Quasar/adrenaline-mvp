"""The middleware chain the kernel runs around every feature call.

A feature does only its own work: quote a brief, send it, simulate it, pick a
running job back up. Everything that wraps that work (the actor's scope, the
run mode, cost, approval, the attempt ledger, quality checks, policy) is a
middleware node in `adrenaline/middleware/`, applied here in `order` to every
call whose cost class it `applies` to. A feature never imports one.

A call goes through up to three passes:

    quote   price the brief, nothing recorded           every middleware's quote()
    start   approve and record the attempt              quote() if not yet, then start()
    run     send (or simulate, or resume) the work      send(), the work, finish() in reverse

Start and run are separate so the caller can return the recorded attempt at
once and run the work in the background.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any, Protocol
from uuid import UUID

from adrenaline.core import trace
from adrenaline.core.actor import Actor
from adrenaline.kernel.contract import CostClass, MiddlewareManifest
from adrenaline.kernel.modes import Mode, current


class OutcomeStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"  # the provider may have taken it; never resend
    RUNNING = "running"  # still going; resume later
    UNCHANGED = "unchanged"  # nothing new was learned; the record stands
    ERROR = "error"  # the work raised; `error` says what


@dataclass(slots=True)
class Outcome:
    """What a feature's work ended with. Middleware reads it on the way out."""

    status: OutcomeStatus
    stored: Any = None  # a stored output, with key, sha256 and size
    probe: Any = None  # measured facts about the output
    usage: Any = None  # what the provider reports it billed
    message: str | None = None
    error: Exception | None = None
    issues: list[str] = field(default_factory=list[str])
    value: Any = None  # what the work produced for the caller, like a reasoning answer


class Work(Protocol):
    """What a feature exposes to be run through the chain."""

    live: bool  # False when no provider is configured: it can only be simulated

    def quote(self, brief: Any) -> Any: ...
    async def send(self, call: Call) -> Outcome: ...
    async def simulate(self, call: Call) -> Outcome: ...
    async def resume(self, call: Call) -> Outcome: ...
    def expect(self, call: Call) -> Any: ...


@dataclass(slots=True)
class Call:
    """One feature call, filled in by the middleware as it passes through."""

    node: str
    work: Work
    actor: Actor
    cost: CostClass
    mode: Mode = field(default_factory=current)
    brief: Any = None
    confirmed: Decimal | None = None  # the amount the person approved
    background: bool = False
    attempt_id: UUID | None = None
    resuming: bool = False
    # Set by middleware:
    quoted: bool = False
    simulated: bool = False
    estimate: Any = None  # model, request and priced cost
    request: Any = None  # the request as recorded; the work sends exactly this
    model_id: str | None = None
    job_id: str | None = None
    recorded_status: str | None = None
    price: Callable[[Any], Any] | None = None  # usage -> actual cost
    accepted: Callable[[str], Awaitable[None]] | None = None
    facts: dict[str, Any] = field(default_factory=dict[str, Any])

    async def accept(self, job_id: str) -> None:
        """The work reports the provider's job id as soon as it is known."""
        self.job_id = job_id
        if self.accepted is not None:
            await self.accepted(job_id)


class Middleware:
    """Base for middleware: override the passes it takes part in."""

    async def quote(self, call: Call) -> None:
        return None

    async def start(self, call: Call) -> None:
        return None

    async def send(self, call: Call) -> None:
        return None

    async def finish(self, call: Call, outcome: Outcome) -> None:
        return None


@dataclass(frozen=True, slots=True)
class Link:
    node: str
    manifest: MiddlewareManifest
    middleware: Middleware


class Chain:
    def __init__(self, steps: list[Link]) -> None:
        self.steps = sorted(steps, key=lambda step: step.manifest.order)

    def wrapping(self, call: Call) -> list[Middleware]:
        return [step.middleware for step in self.steps if call.cost in step.manifest.applies]

    async def quote(self, call: Call) -> Call:
        for middleware in self.wrapping(call):
            await middleware.quote(call)
        call.quoted = True
        return call

    async def start(self, call: Call) -> Call:
        """Quote (unless the caller already did), then approve and record."""
        if not call.quoted:
            await self.quote(call)
        for middleware in self.wrapping(call):
            await middleware.start(call)
        return call

    async def run(self, call: Call) -> Outcome:
        chain = self.wrapping(call)
        for middleware in chain:
            await middleware.send(call)
        try:
            if call.resuming:
                outcome = await call.work.resume(call)
            elif call.simulated:
                trace.event("kernel", "simulated", status="ok", node=call.node)
                outcome = await call.work.simulate(call)
            else:
                outcome = await call.work.send(call)
        except Exception as error:
            outcome = Outcome(OutcomeStatus.ERROR, error=error, message=str(error))
        for middleware in reversed(chain):
            await middleware.finish(call, outcome)
        return outcome
