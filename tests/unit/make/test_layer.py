from decimal import Decimal

import pytest

from adrenaline.kernel.testing import offline_kernel
from adrenaline.make.image.schemas import KeyframeBrief
from adrenaline.make.layer import NO_TEXT, MakeLayer, UnmakeableSceneError, scene_prompt
from adrenaline.make.video.schemas import ClipBrief
from adrenaline.plan.handoff import Direction, ProductionPlan
from adrenaline.plan.router.schemas import Route
from adrenaline.plan.storyboard.schemas import Framing, Motion, Render, Scene, Shot, Storyboard

OMNI = "google/gemini-omni-1.2-flash"


def scene(id: str, seconds: float, render: Render = Render.CLIP) -> Scene:
    return Scene(
        id=id,
        beats=("beat",),
        render=render,
        duration_s=seconds,
        shot=Shot(framing=Framing.EXTREME_CLOSE, motion=Motion.PUSH_IN, angle="low"),
        action="Fruit falls into the jar.",
        voiceover="Ten seconds.",
    )


def plan(*routed: tuple[Scene, str]) -> ProductionPlan:
    return ProductionPlan(
        variant="v1",
        aspect_ratio="9:16",
        storyboard=Storyboard(scenes=tuple(s for s, _ in routed)),
        routes=tuple(
            Route(
                scene=s.id,
                node=node,
                model=OMNI if node == "make.video" else None,
                estimate_usd=Decimal(0),
            )
            for s, node in routed
        ),
    )


@pytest.fixture(scope="module")
def layer() -> MakeLayer:
    made = offline_kernel().engine.layer("make")
    assert isinstance(made, MakeLayer)
    return made


def test_the_prompt_says_the_action_then_how_it_is_shot() -> None:
    assert scene_prompt(scene("a", 4)) == (
        "Fruit falls into the jar. Camera: extreme close shot, push in. Angle: low. "
        f"{NO_TEXT} "
        'Voiceover, nobody in frame speaks: "Ten seconds."'
    )


def test_the_prompt_carries_the_shared_look_and_the_voice() -> None:
    the_scene = scene("a", 4).model_copy(update={"cast": ("mia",)})
    direction = Direction(look="warm, handheld UGC", voice="upbeat, in fr-FR", on_camera=True)
    prompt = scene_prompt(the_scene, direction)
    assert "Look: warm, handheld UGC." in prompt
    assert prompt.endswith('Spoken on camera (upbeat, in fr-FR): "Ten seconds."')


@pytest.mark.parametrize(("wanted", "made"), [(5.5, 6), (2, 3), (15, 15), (6, 6)])
def test_a_clip_asks_for_whole_seconds_the_model_accepts(
    layer: MakeLayer, wanted: float, made: int
) -> None:
    the_scene = scene("a", wanted)
    the_plan = plan((the_scene, "make.video"))
    _, brief = layer.scene_work(the_scene, the_plan.routes[0], the_plan)
    assert isinstance(brief, ClipBrief)
    assert (brief.duration_s, brief.aspect_ratio) == (made, "9:16")


def test_a_still_becomes_a_keyframe(layer: MakeLayer) -> None:
    the_scene = scene("a", 2, Render.STILL)
    the_plan = plan((the_scene, "make.image"))
    _, brief = layer.scene_work(the_scene, the_plan.routes[0], the_plan)
    assert isinstance(brief, KeyframeBrief)


def test_a_scene_routed_where_nothing_makes_it_is_refused(layer: MakeLayer) -> None:
    the_scene = scene("a", 2, Render.END_CARD)
    the_plan = plan((the_scene, "make.composition"))
    with pytest.raises(UnmakeableSceneError, match=r"make\.composition cannot make scenes yet"):
        layer.scene_work(the_scene, the_plan.routes[0], the_plan)
