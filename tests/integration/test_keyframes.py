"""The keyframe service with a fake provider and a real database and media."""

from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from adrenaline.assets.store import LocalMediaStore
from adrenaline.core.actor import Actor
from adrenaline.core.errors import ConflictError
from adrenaline.core.ids import UserId
from adrenaline.db.session import SessionFactory
from adrenaline.foundation.catalog import ModelCatalog
from adrenaline.foundation.errors import OutcomeUnknownError, ProviderError
from adrenaline.foundation.google.interactions import JobUsage
from adrenaline.foundation.google.nano_banana import ImageRequest, ImageResult
from adrenaline.foundation.pricing import PricingCatalog
from adrenaline.generation.nano_banana.compiler import KeyframeBrief
from adrenaline.production.keyframes import KeyframeService
from adrenaline.production.models import AttemptStatus
from adrenaline.tenancy.service import TenancyService
from tests.media import ffmpeg_available, make_image

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="needs ffmpeg and ffprobe")

USAGE = JobUsage(
    input_tokens=300, output_tokens_by_modality={"image": 1680}, total_output_tokens=1780
)


class FakeNano:
    def __init__(self, image: bytes | None, *, error: ProviderError | None = None) -> None:
        self.image = image
        self.error = error
        self.calls = 0

    async def generate(self, request: ImageRequest, *, timeout_s: float) -> ImageResult:
        self.calls += 1
        if self.error:
            raise self.error
        return ImageResult(
            job_id=f"v1_{uuid4().hex}",
            provider_status="completed",
            image=self.image,
            mime_type="image/png" if self.image else None,
            usage=USAGE,
            explanation=None if self.image else "I can't make that image.",
        )


@pytest.fixture
async def actor(sessions: SessionFactory) -> Actor:
    return await TenancyService(sessions).create_workspace(UserId(uuid4()), "Lab")


@pytest.fixture(scope="module")
def png(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    path = tmp_path_factory.mktemp("img") / "k.png"
    return make_image(path, width=1536, height=2752).read_bytes()


def service(sessions: SessionFactory, nano: FakeNano, root: Path) -> KeyframeService:
    models = ModelCatalog.load()
    return KeyframeService(
        sessions, models, PricingCatalog.load(models), nano, LocalMediaStore(root)
    )


async def test_keyframe_is_generated_stored_and_priced(
    sessions: SessionFactory, actor: Actor, png: bytes, tmp_path: Path
) -> None:
    keyframes = service(sessions, FakeNano(png), tmp_path)
    estimate = keyframes.estimate(KeyframeBrief(prompt="A presenter."))
    assert estimate.usd == Decimal("0.050400")  # 1680 image tokens x $30/1M

    attempt_id = await keyframes.start(actor, estimate)
    view = await keyframes.run(actor, attempt_id)

    assert view.status is AttemptStatus.SUCCEEDED
    assert view.validation_issues == []
    # 1680 image x $30 + 100 thinking/text x $7.50 + 300 input x $1.50, per 1M
    assert view.actual_usd == Decimal("0.051600")
    assert view.output_key is not None
    assert view.output_key.endswith(".png")
    assert (tmp_path / view.output_key).read_bytes() == png
    with pytest.raises(ConflictError):
        await keyframes.run(actor, attempt_id)


async def test_refusal_is_a_recorded_failure(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    keyframes = service(sessions, FakeNano(None), tmp_path)
    attempt_id = await keyframes.start(actor, keyframes.estimate(KeyframeBrief(prompt="x")))
    view = await keyframes.run(actor, attempt_id)
    assert view.status is AttemptStatus.FAILED
    assert view.error == "I can't make that image."
    assert view.actual_usd is not None  # refused output can still be billed


async def test_ambiguous_generation_is_recorded_not_retried(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    nano = FakeNano(None, error=OutcomeUnknownError("timeout", provider="google"))
    keyframes = service(sessions, nano, tmp_path)
    attempt_id = await keyframes.start(actor, keyframes.estimate(KeyframeBrief(prompt="x")))
    view = await keyframes.run(actor, attempt_id)
    assert view.status is AttemptStatus.OUTCOME_UNKNOWN
    with pytest.raises(ConflictError):
        await keyframes.run(actor, attempt_id)
    assert nano.calls == 1
