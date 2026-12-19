"""The keyframe service with a fake provider and a real database and media."""

from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from adrenaline.core.actor import Actor, Role
from adrenaline.core.errors import ConflictError
from adrenaline.core.ids import UserId, WorkspaceId
from adrenaline.kernel.chain import Call
from adrenaline.kernel.contract import CostClass
from adrenaline.kernel.modes import Mode
from adrenaline.make.image.capability import ImageStep
from adrenaline.make.image.schemas import KeyframeBrief
from adrenaline.middleware.ledger.models import AttemptStatus
from adrenaline.platform.assets.capability import LocalMediaStore
from adrenaline.platform.catalog.capability import JobUsage, ModelCatalog
from adrenaline.platform.db.session import SessionFactory
from adrenaline.platform.generation.capability import MediaKind, Rendered
from adrenaline.platform.providers.errors import OutcomeUnknownError, ProviderError
from adrenaline.platform.providers.google.nano_banana import ImageRequest, ImageResult
from adrenaline.platform.tenancy.service import TenancyService
from tests.harness import Harness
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


def service(nano: FakeNano, root: Path) -> ImageStep:
    return ImageStep(ModelCatalog.load(), nano, LocalMediaStore(root))


async def test_keyframe_is_generated_stored_and_priced(
    sessions: SessionFactory, actor: Actor, png: bytes, tmp_path: Path
) -> None:
    chain = Harness(sessions)
    keyframes = service(FakeNano(png), tmp_path)
    call = await chain.start(keyframes, actor, KeyframeBrief(prompt="A presenter."))
    assert call.estimate.usd == Decimal("0.050400")  # 1680 image tokens x $30/1M

    view = await chain.run(call)

    assert view.status is AttemptStatus.SUCCEEDED
    assert view.validation_issues == []
    # 1680 image x $30 + 100 thinking/text x $7.50 + 300 input x $1.50, per 1M
    assert view.actual_usd == Decimal("0.051600")
    assert view.output_key is not None
    assert view.output_key.endswith(".png")
    assert (tmp_path / view.output_key).read_bytes() == png
    with pytest.raises(ConflictError):
        await chain.run(call)


async def test_refusal_is_a_recorded_failure(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    chain = Harness(sessions)
    call = await chain.start(service(FakeNano(None), tmp_path), actor, KeyframeBrief(prompt="x"))
    view = await chain.run(call)
    assert view.status is AttemptStatus.FAILED
    assert view.error == "I can't make that image."
    assert view.actual_usd is not None  # refused output can still be billed


async def test_ambiguous_generation_is_recorded_not_retried(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    nano = FakeNano(None, error=OutcomeUnknownError("timeout", provider="google"))
    chain = Harness(sessions)
    call = await chain.start(service(nano, tmp_path), actor, KeyframeBrief(prompt="x"))
    view = await chain.run(call)
    assert view.status is AttemptStatus.OUTCOME_UNKNOWN
    with pytest.raises(ConflictError):
        await chain.run(call)
    assert nano.calls == 1


async def test_plan_mode_stores_a_placeholder_and_bills_nothing(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    nano = FakeNano(None)
    chain = Harness(sessions)
    call = await chain.start(
        service(nano, tmp_path), actor, KeyframeBrief(prompt="x"), mode=Mode.PLAN
    )
    view = await chain.run(call)
    assert view.simulated
    assert view.status is AttemptStatus.SUCCEEDED
    assert view.actual_usd == Decimal(0)
    assert view.estimated_usd == Decimal("0.050400")
    assert nano.calls == 0


def direct_call(step: ImageStep, brief: KeyframeBrief) -> Call:
    """A call as the chain hands it to the step, without the chain."""
    actor = Actor(UserId(uuid4()), WorkspaceId(uuid4()), Role.OWNER)
    call = Call(node="make.image", work=step, actor=actor, cost=CostClass.PAID)
    call.attempt_id = uuid4()
    call.request = step.quote(brief).request.model_dump(mode="json")
    return call


async def test_the_step_returns_the_stored_image(png: bytes, tmp_path: Path) -> None:
    step = service(FakeNano(png), tmp_path)
    call = direct_call(step, KeyframeBrief(prompt="A presenter."))
    outcome = await step.send(call)
    assert outcome.value == Rendered(
        key=outcome.stored.key,
        kind=MediaKind.IMAGE,
        width=1536,
        height=2752,
        attempt_id=call.attempt_id,
    )


async def test_plan_mode_returns_a_placeholder_of_the_right_shape(tmp_path: Path) -> None:
    step = service(FakeNano(None), tmp_path)
    call = direct_call(step, KeyframeBrief(prompt="x", aspect_ratio="9:16"))
    rendered = (await step.simulate(call)).value
    assert isinstance(rendered, Rendered)
    assert rendered.simulated
    assert rendered.key.endswith(".simulated.png")
    assert (rendered.width, rendered.height) == (180, 320)


async def test_without_a_provider_the_step_only_plans(tmp_path: Path) -> None:
    step = ImageStep(ModelCatalog.load(), None, LocalMediaStore(tmp_path))
    assert not step.live
    with pytest.raises(ProviderError, match="no image provider"):
        await step.send(direct_call(step, KeyframeBrief(prompt="x")))


async def test_an_identical_request_already_paid_for_is_reused_not_sent(
    sessions: SessionFactory, actor: Actor, png: bytes, tmp_path: Path
) -> None:
    chain = Harness(sessions)
    nano = FakeNano(png)
    keyframes = service(nano, tmp_path)
    brief = KeyframeBrief(prompt="A presenter, reused.")
    first = await chain.run(await chain.start(keyframes, actor, brief))

    again = await chain.start(keyframes, actor, brief)
    outcome = await chain.runner.run(again)

    assert nano.calls == 1
    assert again.attempt_id == first.id
    assert isinstance(outcome.value, Rendered)
    assert outcome.value.key == first.output_key
    assert (await chain.view(again)).actual_usd == first.actual_usd  # the record is unchanged


async def test_no_more_calls_are_in_flight_than_the_model_allows(
    sessions: SessionFactory, actor: Actor, png: bytes, tmp_path: Path
) -> None:
    import asyncio

    class SlowNano(FakeNano):
        in_flight = 0
        most = 0

        async def generate(self, request: ImageRequest, *, timeout_s: float) -> ImageResult:
            SlowNano.in_flight += 1
            SlowNano.most = max(SlowNano.most, SlowNano.in_flight)
            await asyncio.sleep(0.05)
            SlowNano.in_flight -= 1
            return await super().generate(request, timeout_s=timeout_s)

    chain = Harness(sessions, cap_usd=Decimal(10))
    keyframes = service(SlowNano(png), tmp_path)
    calls = [
        await chain.start(keyframes, actor, KeyframeBrief(prompt=f"Frame {i}.")) for i in range(9)
    ]
    await asyncio.gather(*(chain.runner.run(call) for call in calls))

    limit = ModelCatalog.load().get(keyframes.model_id).max_concurrency
    assert SlowNano.most == limit
