from uuid import uuid4

import pytest

from adrenaline.core.actor import Actor
from adrenaline.core.ids import UserId
from adrenaline.kernel.chain import OutcomeStatus
from adrenaline.kernel.layer import Run
from adrenaline.kernel.modes import Mode
from adrenaline.kernel.testing import offline_kernel
from adrenaline.platform.db.session import SessionFactory
from adrenaline.platform.tenancy.service import TenancyService
from tests.harness import Harness
from tests.samples import understanding


@pytest.fixture
async def actor(sessions: SessionFactory) -> Actor:
    return await TenancyService(sessions).create_workspace(UserId(uuid4()), "Lab")


async def test_decide_runs_through_the_chain_in_plan_mode_for_nothing(
    sessions: SessionFactory, actor: Actor
) -> None:
    harness = Harness(sessions)
    run = Run(harness.runner, actor, Mode.PLAN)

    decision = await offline_kernel().engine.run(run, understanding(), start="decide")

    ran = {item.node: item for item in run.ran}
    assert sorted(ran) == [
        "decide.captions",
        "decide.cast",
        "decide.edit",
        "decide.environment.light_and_time",
        "decide.environment.location",
        "decide.environment.set_and_props",
        "decide.format",
        "decide.hook",
        "decide.output",
        "decide.script",
        "decide.strategy",
        "decide.style",
        "decide.voice",
    ]
    assert all(item.status is OutcomeStatus.SUCCEEDED for item in run.ran)
    assert decision.briefs[0].product_shots is None  # no photos, so no shots to plan
    assert not ran["decide.output"].simulated  # free work runs in every mode
    assert all(item.simulated for node, item in ran.items() if node != "decide.output")
    assert all(item.estimate_usd > 0 for node, item in ran.items() if node != "decide.output")
    assert run.committed_usd == 0
    [brief] = decision.briefs
    assert brief.script.value.duration_s == brief.format.value.duration_s
    assert brief.output.value.aspect_ratios == ("9:16",)
    assert brief.cast is not None
    assert brief.offer is None  # no step decides it yet
    assert brief.environment is not None
