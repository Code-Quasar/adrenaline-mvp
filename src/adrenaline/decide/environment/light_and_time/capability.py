"""Decide > Environment > Light and time: when the ad happens, and its light."""

from adrenaline.decide.direction import SettingBrief
from adrenaline.decide.environment.light_and_time.schemas import LightAndTime
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)


class LightAndTimeStep(ReasoningStep[SettingBrief, LightAndTime]):
    version = "decide.environment.light_and_time/1"
    expected_output_tokens = 1000
    system = read_prompt(__file__, "system.md")
    skills = ("art-direction/references/cinematography.md",)
    local = frozenset({Local.CULTURE})

    def prompt(self, brief: SettingBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: SettingBrief) -> LightAndTime:
        return LightAndTime(time_of_day="simulated", light="simulated")


def build(kernel: Kernel) -> LightAndTimeStep:
    return LightAndTimeStep(kernel.get("platform.reasoning", ReasoningRuntime))
