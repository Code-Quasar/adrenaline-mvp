"""Plan > Storyboard: one creative brief turned into scenes, each one thing to render.

Drawn with the art-direction and editing expertise; it may only use the
renders Make can do today, and every script beat is played by a scene.
"""

from adrenaline.decide import checks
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
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)

# The longest clip scene: past it a shot drags, and a long generation drifts.
CLIP_MAX_S = 8.0
# The video model's shortest clip; a shorter scene is billed as this long.
CLIP_MIN_S = 3.0


class StoryboardStep(ReasoningStep[StoryboardBrief, Storyboard]):
    version = "plan.storyboard/2"
    expected_output_tokens = 4000
    system = read_prompt(__file__, "system.md")
    skills = (
        "art-direction",
        "art-direction/references/cinematography.md",
        "art-direction/references/product-presentation.md",
        "editing-and-storytelling/references/edit-craft.md",
    )
    local = frozenset({Local.LANGUAGE, Local.CULTURE})

    def prompt(self, brief: StoryboardBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def review(self, brief: StoryboardBrief, answer: Storyboard) -> tuple[str, ...]:
        understanding = brief.understanding
        source = checks.source_text(understanding)
        printed = checks.printed(understanding)
        problems: list[str] = []
        for scene in answer.scenes:
            where = f"scene {scene.id}"
            problems += checks.ungrounded(f"{where} voiceover", scene.voiceover, source)
            problems += checks.ungrounded(f"{where} on-screen text", scene.on_screen_text, source)
            problems += checks.text_in_frame(f"{where} action", scene.action, printed)
            problems += checks.fits_time(where, scene.voiceover, scene.duration_s)
            problems += checks.title_fits(where, scene.on_screen_text, scene.voiceover)
            if scene.render is Render.CLIP and not CLIP_MIN_S <= scene.duration_s <= CLIP_MAX_S:
                problems.append(
                    f"{where}: a clip lasts {CLIP_MIN_S:g} to {CLIP_MAX_S:g} s, not "
                    f"{scene.duration_s:g} s. Merge a short shot into its neighbour of the same "
                    "beat, or split a long one"
                )
        lines = [
            line for scene in answer.scenes for line in (scene.voiceover, scene.on_screen_text)
        ]
        problems += checks.one_address(understanding.market.language, lines)
        return tuple(problems)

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
