"""Decide > Environment > Set and props: what is in the place besides the people."""

from adrenaline.decide.direction import SettingBrief
from adrenaline.decide.environment.set_and_props.schemas import SetAndProps
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)


class SetAndPropsStep(ReasoningStep[SettingBrief, SetAndProps]):
    version = "decide.environment.set_and_props/1"
    expected_output_tokens = 1000
    system = read_prompt(__file__, "system.md")
    skills = ("art-direction/references/product-presentation.md",)
    local = frozenset({Local.CULTURE})

    def prompt(self, brief: SettingBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: SettingBrief) -> SetAndProps:
        return SetAndProps()


def build(kernel: Kernel) -> SetAndPropsStep:
    return SetAndPropsStep(kernel.get("platform.reasoning", ReasoningRuntime))
