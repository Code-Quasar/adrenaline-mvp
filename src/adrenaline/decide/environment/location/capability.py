"""Decide > Environment > Location: where the ad happens."""

from adrenaline.decide.direction import DirectionBrief
from adrenaline.decide.environment.location.schemas import Location
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)


class LocationStep(ReasoningStep[DirectionBrief, Location]):
    version = "decide.environment.location/1"
    expected_output_tokens = 1200
    system = read_prompt(__file__, "system.md")
    skills = ("art-direction/references/advertising-registers.md",)
    local = frozenset({Local.CULTURE})

    def prompt(self, brief: DirectionBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: DirectionBrief) -> Location:
        return Location(place="Simulated in plan mode: no model chose the place.")


def build(kernel: Kernel) -> LocationStep:
    return LocationStep(kernel.get("platform.reasoning", ReasoningRuntime))
