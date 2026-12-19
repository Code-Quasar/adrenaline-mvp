"""Decide > Style: the look and the camera language every scene shares."""

from adrenaline.decide.direction import DirectionBrief
from adrenaline.decide.style.schemas import Style
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)


class StyleStep(ReasoningStep[DirectionBrief, Style]):
    version = "decide.style/1"
    expected_output_tokens = 2000
    system = read_prompt(__file__, "system.md")
    skills = (
        "art-direction",
        "art-direction/references/advertising-registers.md",
        "art-direction/references/cinematography.md",
    )
    local = frozenset({Local.CULTURE})

    def prompt(self, brief: DirectionBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: DirectionBrief) -> Style:
        return Style(look="Simulated in plan mode: no model chose the look.", camera="simulated")


def build(kernel: Kernel) -> StyleStep:
    return StyleStep(kernel.get("platform.reasoning", ReasoningRuntime))
