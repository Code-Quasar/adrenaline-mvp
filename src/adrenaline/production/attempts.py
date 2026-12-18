"""Recording paid attempts: one row per provider call, written before it is sent.

Every generation service (clips, keyframes) goes through this recorder, so
the safety rules live in one place: start before sending, one submission per
attempt, ambiguous outcomes recorded and never resent, actual cost from the
provider's reported usage.
"""

from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select

from adrenaline.assets.store import StoredObject
from adrenaline.core import trace
from adrenaline.core.actor import Actor
from adrenaline.core.errors import ConflictError, NotFoundError
from adrenaline.db.session import SessionFactory
from adrenaline.foundation.catalog import ModelSpec
from adrenaline.foundation.errors import ProviderError
from adrenaline.foundation.google.interactions import FrozenRequest, JobUsage
from adrenaline.foundation.pricing import BillingUnit, Cost, PricingCatalog
from adrenaline.production.models import AttemptStatus, GenerationAttempt

# Output modalities billed at their own rate; everything else at the text rate.
_MODALITY_UNITS = {
    "video": BillingUnit.OUTPUT_VIDEO_TOKENS,
    "image": BillingUnit.OUTPUT_IMAGE_TOKENS,
}


@dataclass(frozen=True, slots=True)
class Estimate[R: FrozenRequest]:
    model: ModelSpec
    request: R
    cost: Cost

    @property
    def usd(self) -> Decimal:
        return self.cost.usd


@dataclass(frozen=True, slots=True)
class AttemptView:
    id: UUID
    model_id: str
    created_at: datetime
    request: dict[str, Any]
    background: bool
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
    def __init__(self, sessions: SessionFactory, pricing: PricingCatalog) -> None:
        self._sessions = sessions
        self._pricing = pricing

    async def start(self, actor: Actor, estimate: Estimate[Any], *, background: bool) -> UUID:
        """Record the attempt before anything is sent. The caller has authorized the spend."""
        async with self._sessions.begin() as session:
            attempt = GenerationAttempt(
                workspace_id=actor.workspace_id,
                model_id=estimate.model.id,
                compiler_version=estimate.request.compiler_version,
                fingerprint=estimate.request.fingerprint(),
                request=estimate.request.model_dump(mode="json"),
                background=background,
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
            fingerprint=estimate.request.fingerprint(),
        )
        return attempt_id

    async def load(self, actor: Actor, attempt_id: UUID) -> GenerationAttempt:
        async with self._sessions() as session:
            attempt = await session.get(GenerationAttempt, attempt_id)
        if attempt is None or attempt.workspace_id != actor.workspace_id:
            raise NotFoundError("attempt not found")
        return attempt

    async def claim_for_submit(self, actor: Actor, attempt_id: UUID) -> GenerationAttempt:
        """The attempt, if it may be sent now. Each attempt is sent at most once."""
        attempt = await self.load(actor, attempt_id)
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
            self._record_usage(row, usage)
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
    ) -> AttemptView:
        await self.load(actor, attempt_id)
        async with self._sessions.begin() as session:
            row = await session.get_one(GenerationAttempt, attempt_id)
            row.status = status
            row.error_kind = type(error).__name__ if error else None
            row.error_message = str(error) if error else message
            self._record_usage(row, usage)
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

    def _record_usage(self, row: GenerationAttempt, usage: JobUsage | None) -> None:
        if usage is None:
            return
        row.usage = asdict(usage)
        units: dict[BillingUnit, int] = {BillingUnit.INPUT_TOKENS: usage.input_tokens}
        rated = 0
        for modality, unit in _MODALITY_UNITS.items():
            tokens = usage.output_tokens_by_modality.get(modality, 0)
            units[unit] = tokens
            rated += tokens
        # The rest (text, thinking) at the text rate. The raw breakdown is
        # stored above so this split can be reconciled with Google's invoice.
        units[BillingUnit.OUTPUT_TOKENS] = max(usage.total_output_tokens - rated, 0)
        cost = self._pricing.cost(row.model_id, units, today())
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
        estimated_usd=view.estimated_usd,
        actual_usd=view.actual_usd,
        output_key=view.output_key,
        issues=view.validation_issues,
        error=view.error,
    )
