"""The editor's step: its quote, its checks, and the plain edit plan mode cuts with."""

from adrenaline.kernel.testing import offline_kernel
from adrenaline.make.edit.capability import EditStep, plain_edit
from adrenaline.make.edit.schemas import (
    Edit,
    EditBrief,
    EditScene,
    EndCard,
    Shot,
    Title,
    Transition,
)

PRODUCT = '{"name": "Pocket Blender", "features": ["380 ml jar", "30 seconds"]}'


def brief() -> EditBrief:
    def scene(id: str, seconds: float, voiceover: str | None = None) -> EditScene:
        return EditScene(
            scene=id, planned_s=seconds, made_s=seconds + 1, kind="video", purpose=id,
            action="a hand presses the button", voiceover=voiceover,
        )  # fmt: skip

    return EditBrief(
        scenes=(scene("hook", 3, "Un smoothie en 30 secondes."), scene("cta", 4)),
        duration_s=7,
        language="fr-FR",
        tagline="Blend anywhere.",
        brand_colour="#2bb59a",
        end_card_s=2,
        product=PRODUCT,
    )


def step() -> EditStep:
    return offline_kernel().get("make.edit", EditStep)


def test_edit_quotes_one_answer_in_its_schema() -> None:
    quote = step().quote(brief())
    assert step().result_type() is Edit
    assert quote.request.schema_name == "Edit"
    assert "editor" in quote.request.system


def test_a_good_edit_passes() -> None:
    edit = Edit(
        shots=(
            Shot(scene="hook", trim_start_s=0.5, seconds=3),
            Shot(scene="cta", seconds=4.3, transition_in=Transition.FADE, transition_s=0.3),
        ),
        titles=(Title(scene="hook", text="380 ml, zéro vaisselle", seconds=2, emphasis="zéro"),),
        end_card=EndCard(headline="Commandez le vôtre", button="Commander"),
    )
    assert edit.duration_s == 7
    assert step().review(brief(), edit) == ()


def test_a_bad_edit_is_sent_back_with_each_problem() -> None:
    edit = Edit(
        shots=(Shot(scene="cta", seconds=6), Shot(scene="hook", trim_start_s=2, seconds=3)),
        titles=(
            Title(scene="hook", text="Un smoothie en 30 secondes", seconds=0.5),
            Title(scene="cta", text="Seulement 19 euros sur blendy.fr", seconds=2),
        ),
    )
    problems = " | ".join(step().review(brief(), edit))
    assert "in the brief's order" in problems
    assert "longer than the 4 s made" in problems
    assert "repeats the voiceover" in problems
    assert "at least 1.2 s" in problems
    assert "19 is not stated" in problems
    assert "blendy.fr" in problems


def test_plan_mode_cuts_each_scene_as_planned() -> None:
    edit = plain_edit(brief())
    assert [(s.scene, s.seconds, s.transition_in) for s in edit.shots] == [
        ("hook", 3, Transition.CUT),
        ("cta", 4, Transition.CUT),
    ]
    assert edit.end_card == EndCard(headline="Blend anywhere.")
