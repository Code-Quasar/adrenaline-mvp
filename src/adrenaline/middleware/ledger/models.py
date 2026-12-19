"""Generation attempt records.

One row per paid provider attempt, written before the request is sent, so
every submission is accounted for even if the process dies mid-call.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import Enum, ForeignKey, Index, Numeric, String, Text, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from adrenaline.platform.db.base import Base, CreatedAtMixin, IdMixin


class AttemptStatus(StrEnum):
    SUBMITTING = "submitting"  # row saved; request may or may not have left
    RUNNING = "running"  # provider accepted it and returned a job id
    SUCCEEDED = "succeeded"  # media stored (validation issues are recorded, not fatal)
    FAILED = "failed"  # provider or processing failure with a known outcome
    OUTCOME_UNKNOWN = "outcome_unknown"  # may be running and billed; never resubmit blindly
    CANCELLED = "cancelled"


def _values(statuses: type[AttemptStatus]) -> list[str]:
    return [status.value for status in statuses]


class GenerationAttempt(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "generation_attempts"
    __table_args__ = (Index(None, "workspace_id", "created_at"), Index(None, "fingerprint"))

    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    model_id: Mapped[str] = mapped_column(String(100))
    compiler_version: Mapped[str] = mapped_column(String(50))
    fingerprint: Mapped[str] = mapped_column(String(64))
    request: Mapped[dict[str, Any]] = mapped_column(JSONB)
    background: Mapped[bool]
    # Started in plan or preview mode: priced and recorded, never sent.
    simulated: Mapped[bool] = mapped_column(default=False, server_default=false())
    status: Mapped[AttemptStatus] = mapped_column(
        Enum(AttemptStatus, native_enum=False, length=20, values_callable=_values)
    )
    provider_job_id: Mapped[str | None] = mapped_column(String(200), unique=True)

    estimated_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    estimate_price_versions: Mapped[list[str]] = mapped_column(JSONB)
    actual_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    actual_price_versions: Mapped[list[str] | None] = mapped_column(JSONB)
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    output_key: Mapped[str | None] = mapped_column(String(512))
    output_sha256: Mapped[str | None] = mapped_column(String(64))
    output_bytes: Mapped[int | None]
    probe: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    validation_issues: Mapped[list[str] | None] = mapped_column(JSONB)

    error_kind: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None]
    accepted_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class AttemptEvent(Base):
    """One trace event of an attempt: what an engine component did, and when."""

    __tablename__ = "attempt_events"
    __table_args__ = (Index(None, "attempt_id", "id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)  # time-ordered (UUIDv7)
    attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("generation_attempts.id", ondelete="CASCADE")
    )
    at: Mapped[datetime]
    layer: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(10))
    duration_ms: Mapped[float | None]
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
