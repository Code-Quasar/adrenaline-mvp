"""Decide > Cast: who appears, and how they look, act and dress."""

from adrenaline.decide.cast.schemas import Cast
from adrenaline.decide.direction import DirectionBrief
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)


class CastStep(ReasoningStep[DirectionBrief, Cast]):
    version = "decide.cast/1"
    expected_output_tokens = 2500
    system = read_prompt(__file__, "system.md")
    skills = ("art-direction/references/casting-and-performance.md",)
    local = frozenset({Local.CULTURE})

    def prompt(self, brief: DirectionBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: DirectionBrief) -> Cast:
        return Cast(people=())


def build(kernel: Kernel) -> CastStep:
    return CastStep(kernel.get("platform.reasoning", ReasoningRuntime))
