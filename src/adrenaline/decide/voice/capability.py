"""Decide > Voice: who speaks the lines, and how they sound."""

from adrenaline.decide.direction import DirectionBrief
from adrenaline.decide.voice.schemas import Delivery, Voice
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)


class VoiceStep(ReasoningStep[DirectionBrief, Voice]):
    version = "decide.voice/1"
    expected_output_tokens = 1500
    system = read_prompt(__file__, "system.md")
    skills = ("editing-and-storytelling/references/sound-design.md",)
    local = frozenset({Local.LANGUAGE})

    def prompt(self, brief: DirectionBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: DirectionBrief) -> Voice:
        return Voice(
            delivery=Delivery.VOICEOVER,
            language=brief.understanding.market.language,
            style="simulated",
        )


def build(kernel: Kernel) -> VoiceStep:
    return VoiceStep(kernel.get("platform.reasoning", ReasoningRuntime))
