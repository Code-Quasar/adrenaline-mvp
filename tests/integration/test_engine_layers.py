"""The branches as layers, run through the real middleware chain in plan mode, for $0."""

from pathlib import Path
from uuid import uuid4

import pytest

from adrenaline.core.actor import Actor
from adrenaline.core.ids import UserId
from adrenaline.kernel.layer import Run
from adrenaline.kernel.modes import Mode
from adrenaline.kernel.testing import offline_kernel
from adrenaline.make.handoff import Production
from adrenaline.make.image.placeholder import placeholder_png
from adrenaline.plan.handoff import ProductionPlan
from adrenaline.plan.storyboard.schemas import Render
from adrenaline.platform.db.session import SessionFactory
from adrenaline.platform.tenancy.service import TenancyService
from tests.harness import Harness
from tests.samples import understanding

OMNI = "google/gemini-omni-1.2-flash"
SHOT = {"framing": "medium", "motion": "static"}


@pytest.fixture
async def actor(sessions: SessionFactory) -> Actor:
    return await TenancyService(sessions).create_workspace(UserId(uuid4()), "Lab")


def plan_with_continuity() -> ProductionPlan:
    """Mia holds the product in s1; s2 continues the same moment; s3 is a still of her."""
    scene = {"render": "clip", "duration_s": 4, "shot": SHOT}
    return ProductionPlan.model_validate(
        {
            "variant": "a",
            "storyboard": {
                "scenes": [
                    {
                        **scene,
                        "id": "s1",
                        "beats": ["hook"],
                        "action": "Mia lifts the blender",
                        "cast": ["mia"],
                        "shows_product": True,
                    },
                    {
                        **scene,
                        "id": "s2",
                        "beats": ["demo"],
                        "action": "She presses the button",
                        "cast": ["mia"],
                    },
                    {
                        **scene,
                        "id": "s3",
                        "beats": ["cta"],
                        "action": "Mia smiles",
                        "render": "still",
                        "cast": ["mia"],
                    },
                ]
            },
            "continuity": {
                "identities": [{"person": "mia", "look": "woman, 30, short dark hair"}],
                "product_references": ["ws/photo.png"],
                "links": [{"after": "s1", "scene": "s2"}],
            },
            "routes": [
                {"scene": "s1", "node": "make.video", "model": OMNI},
                {"scene": "s2", "node": "make.video", "model": OMNI},
                {"scene": "s3", "node": "make.image"},
            ],
        }
    )


async def test_make_keeps_the_same_person_product_and_moment_across_scenes(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "photo.png").write_bytes(placeholder_png("1:1")[0])
    harness = Harness(sessions)
    kernel = offline_kernel(media_root=tmp_path)
    run = Run(harness.runner, actor, Mode.PLAN)

    production: Production = await kernel.engine.run(run, plan_with_continuity(), start="make")

    assert run.ran[0].node == "make.image"  # Mia's keyframe comes first
    keyframe, *scenes = [
        await harness.recorder.view(actor, item.attempt_id)
        for item in run.ran
        if item.attempt_id is not None and item.node in ("make.image", "make.video")
    ]
    by_prompt = {view.request["text"].split(".")[0]: view for view in scenes}
    roles = {
        name: [image["role"] for image in view.request["images"]]
        for name, view in by_prompt.items()
    }
    assert roles["Mia lifts the blender"] == ["reference", "reference"]  # Mia, then the product
    assert roles["She presses the button"] == ["first_frame", "reference"]  # s1's last frame
    assert roles["Mia smiles"] == ["reference"]  # no product in frame
    assert keyframe.output_key is not None
    s1 = next(media.media for media in production.scenes if media.scene == "s1")
    assert (tmp_path / f"{s1.key}.last.png").is_file()
    assert [media.scene for media in production.scenes] == ["s1", "s2", "s3"]
    assert run.committed_usd == 0


async def test_one_run_goes_from_understanding_to_rendered_scenes(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    kernel = offline_kernel(media_root=tmp_path)
    run = Run(Harness(sessions).runner, actor, Mode.PLAN)

    production: Production = await kernel.engine.run(
        run, understanding(), start="decide", stop="make"
    )

    nodes = [item.node for item in run.ran]
    assert nodes.index("plan.storyboard") > nodes.index("decide.script")
    assert nodes.index("make.video") > nodes.index("plan.router")
    assert all(media.simulated for media in production.scenes)
    assert run.committed_usd == 0
    [cut] = production.cuts  # one per frame the ad is delivered in: tiktok is 9:16
    assert cut.aspect_ratio == "9:16"
    assert cut.simulated
    assert (tmp_path / cut.key).is_file()
    assert nodes[-1] == "make.composition"


async def test_a_plan_is_priced_by_the_steps_that_will_make_it(
    sessions: SessionFactory, actor: Actor, tmp_path: Path
) -> None:
    kernel = offline_kernel(media_root=tmp_path)
    run = Run(Harness(sessions).runner, actor, Mode.PLAN)

    plan: ProductionPlan = await kernel.engine.run(
        run, understanding(), start="decide", stop="plan"
    )

    assert all(scene.render is Render.CLIP for scene in plan.storyboard.scenes)
    assert all(route.estimate_usd > 0 for route in plan.routes)
    assert plan.estimate_usd > 0
