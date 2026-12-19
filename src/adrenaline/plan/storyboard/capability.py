"""Plan > Storyboard: one creative brief turned into scenes, each one thing to render.

Drawn with the art-direction and editing expertise; it may only use the
renders Make can do today, and every script beat is played by a scene.
"""

from adrenaline.kernel.factory import Kernel
from adrenaline.plan.storyboard.schemas import (
    Framing,
    Motion,
    Render,
    Scene,
    Shot,
    Storyboard,
    StoryboardBrief,
)
from adrenaline.platform.reasoning.capability import ReasoningRuntime, ReasoningStep, read_prompt


class StoryboardStep(ReasoningStep[StoryboardBrief, Storyboard]):
    version = "plan.storyboard/1"
    expected_output_tokens = 4000
    system = read_prompt(__file__, "system.md")
    skills = (
        "art-direction",
        "art-direction/references/cinematography.md",
        "art-direction/references/product-presentation.md",
        "editing-and-storytelling/references/edit-craft.md",
    )

    def prompt(self, brief: StoryboardBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: StoryboardBrief) -> Storyboard:
        """One scene per beat, rendered the first way allowed, every one marked simulated."""
        render = Render.CLIP if Render.CLIP in brief.renders else brief.renders[0]
        return Storyboard(
            scenes=tuple(
                Scene(
                    id=beat.id,
                    beats=(beat.id,),
                    render=render,
                    duration_s=beat.duration_s,
                    shot=Shot(framing=Framing.MEDIUM, motion=Motion.STATIC),
                    action=f"Simulated in plan mode: {beat.action}",
                    shows_product=True,
                    voiceover=beat.voiceover,
                    on_screen_text=beat.on_screen_text,
                )
                for beat in brief.brief.script.value.beats
            )
        )


def build(kernel: Kernel) -> StoryboardStep:
    return StoryboardStep(kernel.get("platform.reasoning", ReasoningRuntime))
