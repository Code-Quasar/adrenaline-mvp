"""Ledger middleware: one row per paid call, written before anything is sent.

Every paid feature call passes through here, so the safety rules live in one
place: record before sending, one submission per attempt, ambiguous outcomes
recorded and never resent, the actual cost from the provider's reported usage.
"""

from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select

from adrenaline.core import trace
from adrenaline.core.actor import Actor
from adrenaline.core.errors import ConflictError, NotFoundError
from adrenaline.kernel.chain import Call, Middleware, Outcome, OutcomeStatus
from adrenaline.kernel.factory import Kernel
from adrenaline.middleware.cost.capability import Cost, Estimate, estimate_of
from adrenaline.middleware.ledger.models import AttemptStatus, GenerationAttempt
from adrenaline.platform.assets.capability import StoredObject
from adrenaline.platform.catalog.capability import JobUsage
from adrenaline.platform.db.capability import Database
from adrenaline.platform.db.session import SessionFactory
from adrenaline.platform.providers.errors import OutcomeUnknownError, ProviderError


@dataclass(frozen=True, slots=True)
class AttemptView:
    id: UUID
    model_id: str
    created_at: datetime
    request: dict[str, Any]
    background: bool
    simulated: bool
    status: AttemptStatus
    provider_job_id: str | None
    estimated_usd: Decimal
    actual_usd: Decimal | None
    output_key: str | None
    output_sha256: str | None
    output_bytes: int | None
    probe: dict[str, Any] | None
    validation_issues: list[str] | None
    error: str | None
    seconds_to_accept: float | None
    seconds_total: float | None


class AttemptRecorder:
    def __init__(self, sessions: SessionFactory) -> None:
        self._sessions = sessions

    async def start(
        self, actor: Actor, estimate: Estimate[Any], *, background: bool, simulated: bool
    ) -> UUID:
        """Record the attempt before anything is sent. The spend is already approved.

        A simulated attempt is priced and traced like any other, and can never be sent.
        """
        async with self._sessions.begin() as session:
            attempt = GenerationAttempt(
                workspace_id=actor.workspace_id,
                model_id=estimate.model.id,
                compiler_version=estimate.request.compiler_version,
                fingerprint=estimate.request.fingerprint(),
                request=estimate.request.model_dump(mode="json"),
                background=background,
                simulated=simulated,
                status=AttemptStatus.SUBMITTING,
                estimated_usd=estimate.usd,
                estimate_price_versions=list(estimate.cost.price_versions),
                submitted_at=now(),
            )
            session.add(attempt)
            await session.flush()
            attempt_id = attempt.id
        trace.attach(attempt_id)
        trace.event(
            "attempt",
            "recorded",
            status="ok",
            model=estimate.model.id,
            estimated_usd=estimate.usd,
            background=background,
            simulated=simulated,
            fingerprint=estimate.request.fingerprint(),
        )
        return attempt_id

    async def reusable(self, actor: Actor, estimate: Estimate[Any]) -> GenerationAttempt | None:
        """The latest paid attempt that made exactly this request and stored its output."""
        async with self._sessions() as session:
            found = await session.execute(
                select(GenerationAttempt)
                .where(
                    GenerationAttempt.workspace_id == actor.workspace_id,
                    GenerationAttempt.model_id == estimate.model.id,
                    GenerationAttempt.fingerprint == estimate.request.fingerprint(),
                    GenerationAttempt.status == AttemptStatus.SUCCEEDED,
                    GenerationAttempt.simulated.is_(False),
                    GenerationAttempt.output_key.is_not(None),
                )
                .order_by(GenerationAttempt.created_at.desc())
                .limit(1)
            )
            return found.scalar_one_or_none()

    async def is_simulated(self, actor: Actor, attempt_id: UUID) -> bool:
        return (await self.load(actor, attempt_id)).simulated

    async def load(self, actor: Actor, attempt_id: UUID) -> GenerationAttempt:
        async with self._sessions() as session:
            attempt = await session.get(GenerationAttempt, attempt_id)
        if attempt is None or attempt.workspace_id != actor.workspace_id:
            raise NotFoundError("attempt not found")
        return attempt

    async def claim_for_submit(self, actor: Actor, attempt_id: UUID) -> GenerationAttempt:
        """The attempt, if it may be sent now. Each attempt is sent at most once."""
        attempt = await self.load(actor, attempt_id)
        if attempt.simulated:
            trace.event("attempt", "submit refused", status="error", simulated=True)
            raise ConflictError("a simulated attempt is never sent")
        if attempt.status is not AttemptStatus.SUBMITTING or attempt.provider_job_id:
            trace.event("attempt", "submit refused", status="error", attempt_status=attempt.status)
            raise ConflictError(f"attempt is {attempt.status}; it will not be submitted again")
        trace.event("attempt", "cleared to send", status="ok")
        return attempt

    async def accepted(self, actor: Actor, attempt_id: UUID, job_id: str) -> None:
        await self.load(actor, attempt_id)
        async with self._sessions.begin() as session:
            row = await session.get_one(GenerationAttempt, attempt_id)
            row.provider_job_id = job_id or None
            row.status = AttemptStatus.RUNNING
            row.accepted_at = now()
        trace.event("attempt", "accepted", status="ok", job_id=job_id)

    async def succeeded(
        self,
        actor: Actor,
        attempt_id: UUID,
        *,
        stored: StoredObject,
        probe: dict[str, Any],
        issues: list[str],
        usage: JobUsage | None,
        cost: Cost | None = None,
    ) -> AttemptView:
        await self.load(actor, attempt_id)
        async with self._sessions.begin() as session:
            row = await session.get_one(GenerationAttempt, attempt_id)
            row.status = AttemptStatus.SUCCEEDED
            row.error_kind = None
            row.error_message = None
            row.output_key = stored.key
            row.output_sha256 = stored.sha256
            row.output_bytes = stored.size
            row.probe = probe
            row.validation_issues = issues
            _record_usage(row, usage, cost)
            row.finished_at = now()
        view = await self.view(actor, attempt_id)
        _report_end(view)
        return view

    async def close_simulated(
        self,
        actor: Actor,
        attempt_id: UUID,
        *,
        stored: StoredObject | None = None,
        probe: dict[str, Any] | None = None,
    ) -> AttemptView:
        """Close a simulated attempt: nothing was sent and nothing was billed."""
        attempt = await self.load(actor, attempt_id)
        if not attempt.simulated or attempt.status is not AttemptStatus.SUBMITTING:
            raise ConflictError(f"attempt is {attempt.status}; it cannot be simulated")
        async with self._sessions.begin() as session:
            row = await session.get_one(GenerationAttempt, attempt_id)
            row.status = AttemptStatus.SUCCEEDED
            row.actual_usd = Decimal(0)
            row.actual_price_versions = []
            if stored is not None:
                row.output_key = stored.key
                row.output_sha256 = stored.sha256
                row.output_bytes = stored.size
            row.probe = probe
            row.validation_issues = []
            row.finished_at = now()
        view = await self.view(actor, attempt_id)
        _report_end(view)
        return view

    async def finished(
        self,
        actor: Actor,
        attempt_id: UUID,
        status: AttemptStatus,
        *,
        error: ProviderError | None = None,
        message: str | None = None,
        usage: JobUsage | None = None,
        cost: Cost | None = None,
    ) -> AttemptView:
        await self.load(actor, attempt_id)
        async with self._sessions.begin() as session:
            row = await session.get_one(GenerationAttempt, attempt_id)
            row.status = status
            row.error_kind = type(error).__name__ if error else None
            row.error_message = str(error) if error else message
            _record_usage(row, usage, cost)
            row.finished_at = now()
        view = await self.view(actor, attempt_id)
        _report_end(view)
        return view

    async def view(self, actor: Actor, attempt_id: UUID) -> AttemptView:
        return _view(await self.load(actor, attempt_id))

    async def recent(self, actor: Actor, *, limit: int = 50) -> list[AttemptView]:
        async with self._sessions() as session:
            rows = await session.scalars(
                select(GenerationAttempt)
                .where(GenerationAttempt.workspace_id == actor.workspace_id)
                .order_by(GenerationAttempt.created_at.desc())
                .limit(limit)
            )
            return [_view(row) for row in rows]


def _record_usage(row: GenerationAttempt, usage: JobUsage | None, cost: Cost | None) -> None:
    if usage is not None:
        row.usage = asdict(usage)
    if cost is not None:
        row.actual_usd = cost.usd
        row.actual_price_versions = list(cost.price_versions)


def now() -> datetime:
    return datetime.now(UTC)


def today() -> date:
    return now().date()


def _view(attempt: GenerationAttempt) -> AttemptView:
    def seconds(end: datetime | None) -> float | None:
        if end is None or attempt.submitted_at is None:
            return None
        return (end - attempt.submitted_at).total_seconds()

    return AttemptView(
        id=attempt.id,
        model_id=attempt.model_id,
        created_at=attempt.created_at,
        request=attempt.request,
        background=attempt.background,
        simulated=attempt.simulated,
        status=attempt.status,
        provider_job_id=attempt.provider_job_id,
        estimated_usd=attempt.estimated_usd,
        actual_usd=attempt.actual_usd,
        output_key=attempt.output_key,
        output_sha256=attempt.output_sha256,
        output_bytes=attempt.output_bytes,
        probe=attempt.probe,
        validation_issues=attempt.validation_issues,
        error=attempt.error_message,
        seconds_to_accept=seconds(attempt.accepted_at),
        seconds_total=seconds(attempt.finished_at),
    )


def _report_end(view: AttemptView) -> None:
    """The event that closes an attempt's story."""
    trace.event(
        "attempt",
        str(view.status),
        status="ok" if view.status is AttemptStatus.SUCCEEDED else "error",
        final=True,
        simulated=view.simulated,
        estimated_usd=view.estimated_usd,
        actual_usd=view.actual_usd,
        output_key=view.output_key,
        issues=view.validation_issues,
        error=view.error,
    )


_CLOSES = {
    OutcomeStatus.FAILED: AttemptStatus.FAILED,
    OutcomeStatus.CANCELLED: AttemptStatus.CANCELLED,
    OutcomeStatus.UNKNOWN: AttemptStatus.OUTCOME_UNKNOWN,
}


class Ledger(Middleware):
    """Records the attempt at start, clears it to send, and closes it with the outcome."""

    def __init__(self, recorder: AttemptRecorder) -> None:
        self.recorder = recorder

    async def start(self, call: Call) -> None:
        if call.resuming:
            return
        estimate = estimate_of(call)
        if not call.simulated:
            # The same request already paid for and stored: use it, never pay twice.
            done = await self.recorder.reusable(call.actor, estimate)
            if done is not None and done.output_key is not None:
                call.attempt_id = done.id
                call.facts["reused"] = done.output_key
                trace.event("attempt", "reused", status="ok", output_key=done.output_key)
                return
        call.attempt_id = await self.recorder.start(
            call.actor, estimate, background=call.background, simulated=call.simulated
        )

    async def send(self, call: Call) -> None:
        if call.attempt_id is None:
            raise RuntimeError("run a call after start, or give it an attempt to resume")
        attempt_id = call.attempt_id
        reused = "reused" in call.facts
        if call.resuming or reused or await self.recorder.is_simulated(call.actor, attempt_id):
            attempt = await self.recorder.load(call.actor, attempt_id)
        else:
            attempt = await self.recorder.claim_for_submit(call.actor, attempt_id)
        # What was recorded is what is sent: the work reads the request from here.
        call.simulated = attempt.simulated
        call.request = attempt.request
        call.model_id = attempt.model_id
        call.job_id = attempt.provider_job_id
        call.recorded_status = str(attempt.status)
        call.background = attempt.background
        call.facts["workspace_id"] = attempt.workspace_id

        async def accepted(job_id: str) -> None:
            await self.recorder.accepted(call.actor, attempt_id, job_id)

        call.accepted = accepted

    async def finish(self, call: Call, outcome: Outcome) -> None:
        if call.attempt_id is None:
            return
        if "reused" in call.facts:  # the earlier attempt's record stands as it is
            call.facts["attempt"] = await self.recorder.view(call.actor, call.attempt_id)
            return
        actor, attempt_id = call.actor, call.attempt_id
        cost = call.price(outcome.usage) if call.price and outcome.usage is not None else None
        match outcome.status:
            case OutcomeStatus.SUCCEEDED if call.simulated:
                await self.recorder.close_simulated(
                    actor, attempt_id, stored=outcome.stored, probe=_facts(outcome.probe)
                )
            case OutcomeStatus.SUCCEEDED:
                await self.recorder.succeeded(
                    actor,
                    attempt_id,
                    stored=outcome.stored,
                    probe=_facts(outcome.probe) or {},
                    issues=outcome.issues,
                    usage=outcome.usage,
                    cost=cost,
                )
            case OutcomeStatus.RUNNING | OutcomeStatus.UNCHANGED:
                pass  # still going, or nothing new: the record stands
            case OutcomeStatus.ERROR:
                error = outcome.error
                status = (
                    AttemptStatus.OUTCOME_UNKNOWN
                    if isinstance(error, OutcomeUnknownError)
                    or not isinstance(error, ProviderError)
                    else AttemptStatus.FAILED
                )
                provider_error = error if isinstance(error, ProviderError) else None
                message = None if provider_error else f"{type(error).__name__}: {error}"
                await self.recorder.finished(
                    actor, attempt_id, status, error=provider_error, message=message
                )
            case _:
                await self.recorder.finished(
                    actor,
                    attempt_id,
                    _CLOSES[outcome.status],
                    message=outcome.message,
                    usage=outcome.usage,
                    cost=cost,
                )
        call.facts["attempt"] = await self.recorder.view(actor, attempt_id)


def _facts(probe: object) -> dict[str, Any] | None:
    if probe is None:
        return None
    if isinstance(probe, dict):
        return cast(dict[str, Any], probe)
    return asdict(cast(Any, probe))


def build(kernel: Kernel) -> Ledger:
    return Ledger(AttemptRecorder(kernel.get("platform.db", Database).sessions))
