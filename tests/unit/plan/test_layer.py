from typing import Any

import pytest

from adrenaline.decide.handoff import CreativeBrief
from adrenaline.decide.script.schemas import Beat, Purpose, Script
from adrenaline.plan.layer import (
    StoryboardMismatchError,
    cast_identities,
    check_plays,
    direction_of,
    finish_of,
)
from adrenaline.plan.storyboard.schemas import Framing, Motion, Render, Scene, Shot, Storyboard
from adrenaline.understand.brand.schemas import BrandColour, BrandKit
from tests.samples import understanding
from tests.unit.test_handoffs import brief as brief_data


def creative(**changes: Any) -> CreativeBrief:
    return CreativeBrief.model_validate(brief_data(**changes))


def board(*plays: tuple[str, ...]) -> Storyboard:
    shot = Shot(framing=Framing.MEDIUM, motion=Motion.STATIC)
    return Storyboard(
        scenes=tuple(
            Scene(id=f"s{i}", beats=beats, render=Render.CLIP, duration_s=3, shot=shot, action="x")
            for i, beats in enumerate(plays)
        )
    )


SCRIPT = Script(
    beats=tuple(
        Beat(id=id, purpose=purpose, action="x", duration_s=3)
        for id, purpose in (("hook", Purpose.HOOK), ("demo", Purpose.DEMO), ("cta", Purpose.CTA))
    )
)


def test_a_storyboard_may_split_a_beat_into_several_scenes() -> None:
    check_plays(board(("hook",), ("demo",), ("demo",), ("cta",)), SCRIPT)


@pytest.mark.parametrize(
    ("plays", "problem"),
    [
        ((("hook",), ("cta",)), r"no scene plays \['demo'\]"),
        ((("hook",), ("demo", "outro"), ("cta",)), r"beats the script lacks: \['outro'\]"),
        ((("hook",), ("cta",), ("demo",)), "out of order"),
    ],
)
def test_a_storyboard_must_play_the_script(
    plays: tuple[tuple[str, ...], ...], problem: str
) -> None:
    with pytest.raises(StoryboardMismatchError, match=problem):
        check_plays(board(*plays), SCRIPT)


def test_the_cast_becomes_identities_with_their_look_and_photo() -> None:
    [mia] = cast_identities(creative())
    assert mia.person == "mia"
    assert mia.look == "short dark hair, 25-35; wearing trench coat"


def test_the_direction_says_the_look_place_light_and_voice() -> None:
    direction = direction_of(creative())
    assert direction.look == (
        "bright handheld UGC; camera phone, close; in city train; morning, soft daylight; "
        "props: tote bag"
    )
    assert direction.voice == "in en-US"
    assert not direction.on_camera


def test_the_finish_takes_the_frames_captions_music_and_brand() -> None:
    brand = BrandKit(
        name="Blendy", voice=("warm",), colours=(BrandColour(name="mint", hex="#2bb59a"),)
    )
    given = understanding().model_copy(update={"brand": brand})
    output = brief_data()["output"]
    output["value"]["end_card"] = {"logo": True, "text": "Blend anywhere.", "seconds": 2}
    edit = {
        "value": {
            "pacing": "fast",
            "transitions": "hard cuts",
            "music": {"mood": "warm acoustic", "energy": "upbeat"},
        }
    }
    finish = finish_of(creative(output=output, edit=edit), given)
    assert finish.aspect_ratios == ("9:16",)
    assert finish.captions
    assert finish.music == "warm acoustic, upbeat"
    assert finish.end_card is not None
    assert (finish.end_card.text, finish.end_card.colour, finish.end_card.logo) == (
        "Blend anywhere.",
        "#2bb59a",
        None,  # the brand has no logo
    )


STORYBOARD_ = board(("b1",), ("b2",), ("b3",))


def test_scenes_nothing_makes_yet_are_made_as_stills_that_show_the_product() -> None:
    from adrenaline.plan.layer import fit_renders
    from adrenaline.plan.storyboard.schemas import Render

    storyboard = STORYBOARD_.model_copy(
        update={
            "scenes": (
                STORYBOARD_.scenes[0].model_copy(update={"render": Render.PRODUCT_COMPOSITE}),
                *STORYBOARD_.scenes[1:],
            )
        }
    )
    fitted = fit_renders(storyboard)
    assert fitted.scenes[0].render is Render.STILL
    assert fitted.scenes[0].shows_product
    assert fitted.scenes[1:] == STORYBOARD_.scenes[1:]


def test_a_line_repeated_on_the_next_scene_is_said_once() -> None:
    from adrenaline.plan.layer import say_once

    first, second, *rest = STORYBOARD_.scenes
    storyboard = STORYBOARD_.model_copy(
        update={
            "scenes": (
                first.model_copy(update={"voiceover": "Blend anywhere."}),
                second.model_copy(update={"voiceover": "Blend anywhere."}),
                *rest,
            )
        }
    )
    said = say_once(storyboard)
    assert said.scenes[0].voiceover == "Blend anywhere."
    assert said.scenes[1].voiceover is None
