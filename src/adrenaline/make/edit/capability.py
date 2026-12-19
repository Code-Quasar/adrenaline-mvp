"""Make > Edit: the made scenes cut into the ad, as data a renderer draws.

The editor sees each scene as it was really made (its length, its kind) and
what it plays, and decides the trims, the transitions, the titles and the end
card. Titles are reviewed like every other line: grounded in the product,
short enough to read, never a repeat of the voiceover. The renderer turns
the edit into the file; nothing is drawn here.
"""

from adrenaline.decide import checks
from adrenaline.kernel.factory import Kernel
from adrenaline.make.edit.schemas import (
    MIN_SHOT_S,
    Edit,
    EditBrief,
    EndCard,
    Shot,
    Title,
    TitleAnimation,
)
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)

# How close the cut must come to the length asked for.
DURATION_TOLERANCE_S = 0.1
# A title needs this long to be read.
MIN_TITLE_S = 1.2


class EditStep(ReasoningStep[EditBrief, Edit]):
    version = "make.edit/1"
    expected_output_tokens = 3000
    system = read_prompt(__file__, "system.md")
    skills = (
        "editing-and-storytelling/references/edit-craft.md",
        "editing-and-storytelling/references/typography-and-text.md",
    )
    local = frozenset({Local.LANGUAGE})

    def prompt(self, brief: EditBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def review(self, brief: EditBrief, answer: Edit) -> tuple[str, ...]:
        problems: list[str] = []
        scenes = {scene.scene: scene for scene in brief.scenes}
        order = [shot.scene for shot in answer.shots]
        if order != [scene.scene for scene in brief.scenes]:
            problems.append(f"the shots play {order}; play every scene once, in the brief's order")
        for shot in answer.shots:
            scene = scenes.get(shot.scene)
            if scene is None:
                continue
            if shot.trim_start_s + shot.seconds > scene.made_s + 0.05:
                problems.append(
                    f"shot {shot.scene}: {shot.trim_start_s:g} s trimmed plus {shot.seconds:g} s "
                    f"played is longer than the {scene.made_s:g} s made"
                )
            if shot.seconds < MIN_SHOT_S:
                problems.append(f"shot {shot.scene}: plays under {MIN_SHOT_S:g} s; give it more")
        if abs(answer.duration_s - brief.duration_s) > DURATION_TOLERANCE_S:
            problems.append(
                f"the cut lasts {answer.duration_s:.2f} s (shots less transitions); it must "
                f"last {brief.duration_s:g} s"
            )
        plays = {shot.scene: shot.seconds for shot in answer.shots}
        for title in answer.titles:
            where = f"title on {title.scene}"
            scene = scenes.get(title.scene)
            problems += checks.ungrounded(where, title.text, brief.product)
            problems += checks.title_fits(where, title.text, scene.voiceover if scene else None)
            if title.seconds < MIN_TITLE_S:
                problems.append(f"{where}: shows {title.seconds:g} s; at least {MIN_TITLE_S:g} s")
            if title.scene in plays and title.at_s + title.seconds > plays[title.scene] + 0.05:
                problems.append(f"{where}: runs past the end of its shot")
            if title.emphasis and title.emphasis.lower() not in title.text.lower():
                problems.append(f"{where}: the emphasis '{title.emphasis}' is not in the text")
        if answer.end_card is not None:
            problems += checks.ungrounded("end card", answer.end_card.headline, brief.product)
            problems += checks.title_fits("end card", answer.end_card.headline)
        return tuple(problems)

    def example(self, brief: EditBrief) -> Edit:
        """Plan mode's edit: hard cuts at the planned lengths, the storyboard's own titles."""
        return plain_edit(brief)


def plain_edit(brief: EditBrief) -> Edit:
    """The edit with no editor: every scene at its planned length, cut hard, the
    storyboard's titles popped in at the top. Also the cut when no model answers."""
    shots = tuple(
        Shot(scene=scene.scene, seconds=min(scene.planned_s, scene.made_s))
        for scene in brief.scenes
    )
    titles = tuple(
        Title(
            scene=scene.scene,
            text=scene.on_screen_text,
            seconds=min(scene.planned_s, scene.made_s),
            animation=TitleAnimation.POP,
        )
        for scene in brief.scenes
        if scene.on_screen_text
    )
    end_card = EndCard(headline=brief.tagline) if brief.tagline and brief.end_card_s else None
    return Edit(shots=shots, titles=titles, end_card=end_card, accent_colour=brief.brand_colour)


def build(kernel: Kernel) -> EditStep:
    return EditStep(kernel.get("platform.reasoning", ReasoningRuntime))
