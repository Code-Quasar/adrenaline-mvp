"""Decide > Captions: whether the spoken words are shown, and how."""

from adrenaline.decide.captions.schemas import Captions
from adrenaline.decide.direction import DirectionBrief
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)


class CaptionsStep(ReasoningStep[DirectionBrief, Captions]):
    version = "decide.captions/1"
    expected_output_tokens = 1000
    system = read_prompt(__file__, "system.md")
    skills = ("editing-and-storytelling/references/typography-and-text.md",)
    local = frozenset({Local.LANGUAGE})

    def prompt(self, brief: DirectionBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: DirectionBrief) -> Captions:
        return Captions(burn_in=True, language=brief.understanding.market.language)


def build(kernel: Kernel) -> CaptionsStep:
    return CaptionsStep(kernel.get("platform.reasoning", ReasoningRuntime))
