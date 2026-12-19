import pytest

from adrenaline.plan.router.capability import RouterStep, UnroutableSceneError
from adrenaline.plan.router.schemas import RouterBrief
from adrenaline.plan.storyboard.schemas import Framing, Motion, Render, Scene, Shot, Storyboard


def scene(id: str, render: Render) -> Scene:
    shot = Shot(framing=Framing.MEDIUM, motion=Motion.STATIC)
    return Scene(id=id, beats=("b",), render=render, duration_s=3, shot=shot, action="x")


def test_clips_go_to_video_and_stills_to_image() -> None:
    board = Storyboard(scenes=(scene("a", Render.CLIP), scene("b", Render.STILL)))
    routing = RouterStep().compute(RouterBrief(storyboard=board))
    assert [(r.scene, r.node) for r in routing.routes] == [("a", "make.video"), ("b", "make.image")]
    assert all(r.model for r in routing.routes)


def test_a_render_nothing_makes_yet_is_refused() -> None:
    board = Storyboard(scenes=(scene("a", Render.END_CARD),))
    with pytest.raises(UnroutableSceneError, match="nothing makes end_card scenes yet"):
        RouterStep().compute(RouterBrief(storyboard=board))
