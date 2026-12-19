"""HTTP contracts for the internal Engine Console."""

from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class KeyframeBriefInput(FrozenSchema):
    prompt: str = Field(min_length=1, max_length=8000)
    aspect_ratio: str = "9:16"
    image_size: str = "2K"
    references: tuple[str, ...] = ()


class ClipBriefInput(FrozenSchema):
    prompt: str = Field(min_length=1, max_length=8000)
    duration_s: int = 6
    aspect_ratio: str = "9:16"
    resolution: str = "720p"
    first_frame: str | None = None
    references: tuple[str, ...] = ()
    background: bool = True


# plan: record the exact request and price, send nothing ($0). produce: really generate.
type RunMode = Literal["plan", "produce"]


class KeyframeRunInput(FrozenSchema):
    brief: KeyframeBriefInput
    confirmed_usd: Decimal = Field(ge=0)
    mode: RunMode = "produce"


class ClipRunInput(FrozenSchema):
    brief: ClipBriefInput
    confirmed_usd: Decimal = Field(ge=0)
    mode: RunMode = "produce"


class EstimateResponse(FrozenSchema):
    model_id: str
    model_name: str
    request: dict[str, Any]
    fingerprint: str
    estimated_usd: Decimal
    price_versions: tuple[str, ...]


class RunResponse(FrozenSchema):
    attempt_id: UUID


class UploadResponse(FrozenSchema):
    key: str
    name: str
    mime_type: str
    bytes: int
    sha256: str
    url: str


class AttemptResponse(FrozenSchema):
    id: UUID
    kind: Literal["keyframe", "clip"]
    model_id: str
    created_at: str
    request: dict[str, Any]
    background: bool
    simulated: bool
    status: str
    provider_job_id: str | None
    estimated_usd: Decimal
    actual_usd: Decimal | None
    output_key: str | None
    output_url: str | None
    output_sha256: str | None
    output_bytes: int | None
    probe: dict[str, Any] | None
    validation_issues: list[str] | None
    error: str | None
    seconds_to_accept: float | None
    seconds_total: float | None
