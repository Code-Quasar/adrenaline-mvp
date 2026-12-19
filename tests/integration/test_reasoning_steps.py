"""A reasoning step through the real middleware chain, with a fake model and a real database."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import BaseModel

from adrenaline.core.actor import Actor
from adrenaline.core.ids import UserId
from adrenaline.kernel.contract import CostClass
from adrenaline.kernel.factory import CapabilityUnavailableError
from adrenaline.kernel.modes import Mode
from adrenaline.middleware.ledger.models import AttemptStatus
from adrenaline.platform.assets.capability import LocalMediaStore
from adrenaline.platform.catalog.capability import ModelCatalog, ModelSpec
from adrenaline.platform.db.session import SessionFactory
from adrenaline.platform.reasoning.capability import (
    MalformedAnswerError,
    Reasoned,
    Reasoner,
    ReasoningRequest,
    ReasoningRuntime,
)
from adrenaline.platform.tenancy.service import TenancyService
from adrenaline.understand.product.capability import ProductStep
from adrenaline.understand.product.schemas import ProductProfile, ProductSource
from tests.harness import Harness

PROFILE: dict[str, Any] = {
    "name": "Pocket Blender",
    "category": "kitchen",
    "one_line": "A cordless blender for smoothies on the go.",
    "features": ["USB-C charging"],
    "benefits": [{"benefit": "Smoothies anywhere", "from_feature": "USB-C charging"}],
    "price": "$39",
    "proof_points": [],
    "objections": [],
    "look": {"shape": "cylinder", "colours": ["mint"], "materials": [], "distinctive_details": []},
    "unknowns": ["battery life"],
}
SOURCE = ProductSource(text="Pocket Blender. Cordless, USB-C charging, 380 ml jar. $39.")


class FakeReasoner(Reasoner):
    def __init__(self, error: Exception | None = None) -> None:
        self.requests: list[ReasoningRequest] = []
        self.error = error

    async def answer[T: BaseModel](
        self, request: ReasoningRequest, model: ModelSpec, schema: type[T]
    ) -> Reasoned[T]:
        self.requests.append(request)
        if self.error:
            raise self.error
        return Reasoned(schema.model_validate(PROFILE), model.id, 1000, 3000, Decimal("0.0112"), 1)


@pytest.fixture
async def actor(sessions: SessionFactory) -> Actor:
    return await TenancyService(sessions).create_workspace(UserId(uuid4()), "Lab")


def product(reasoner: Reasoner | None, root: Path) -> ProductStep:
    runtime = ReasoningRuntime(
        ModelCatalog.load(), reasoner, LocalMediaStore(root), "featherless/deepseek-v4-pro"
    )
    return ProductStep(runtime)


async def start(chain: Harness, step: ProductStep, actor: Actor, mode: Mode) -> Any:
    return await chain.start(
        step, actor, SOURCE, node="understand.product", mode=mode, cost=CostClass.REASONING
    )


async def test_a_live_step_is_recorded_priced_and_saved(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    chain, fake = Harness(sessions), FakeReasoner()
    call = await start(chain, product(fake, tmp_path), actor, Mode.PREVIEW)
    assert call.estimate.usd > 0

    outcome = await chain.runner.run(call)
    view = await chain.view(call)

    assert isinstance(outcome.value, ProductProfile)
    assert outcome.value.name == "Pocket Blender"
    assert view.status is AttemptStatus.SUCCEEDED
    assert not view.simulated
    assert view.model_id == "featherless/deepseek-v4-pro"
    # 1000 input x $1.60 + 3000 output x $3.20, per 1M
    assert view.actual_usd == Decimal("0.011200")
    assert fake.requests[0].fingerprint() == call.estimate.request.fingerprint()
    assert view.output_key is not None
    saved = json.loads((tmp_path / view.output_key).read_text())
    assert saved["name"] == "Pocket Blender"


async def test_plan_mode_records_the_request_and_asks_nothing(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    chain, fake = Harness(sessions), FakeReasoner()
    call = await start(chain, product(fake, tmp_path), actor, Mode.PLAN)

    outcome = await chain.runner.run(call)
    view = await chain.view(call)

    assert isinstance(outcome.value, ProductProfile)  # an example, so later steps can run
    assert outcome.value.category == "simulated"
    assert fake.requests == []
    assert view.simulated
    assert view.status is AttemptStatus.SUCCEEDED
    assert view.actual_usd == Decimal(0)
    assert view.estimated_usd == call.estimate.usd


async def test_a_step_with_no_model_runs_only_in_plan_mode(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    with pytest.raises(CapabilityUnavailableError):
        await start(Harness(sessions), product(None, tmp_path), actor, Mode.PREVIEW)


async def test_an_answer_that_never_fits_fails_the_attempt(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    chain = Harness(sessions)
    fake = FakeReasoner(MalformedAnswerError("never fits", provider="openai_compat"))
    call = await start(chain, product(fake, tmp_path), actor, Mode.PREVIEW)

    view = await chain.run(call)

    assert view.status is AttemptStatus.FAILED
    assert view.error is not None
