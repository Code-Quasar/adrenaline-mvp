"""Decide > Edit: the rhythm of the cut, its transitions and its music."""

from adrenaline.decide.direction import DirectionBrief
from adrenaline.decide.edit.schemas import Edit, Music
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)


class EditStep(ReasoningStep[DirectionBrief, Edit]):
    version = "decide.edit/2"
    expected_output_tokens = 1500
    system = read_prompt(__file__, "system.md")
    skills = ("editing-and-storytelling", "editing-and-storytelling/references/edit-craft.md")
    local = frozenset({Local.CULTURE})

    def prompt(self, brief: DirectionBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: DirectionBrief) -> Edit:
        return Edit(
            pacing="simulated", transitions="hard cuts", music=Music(mood="upbeat", energy="medium")
        )


def build(kernel: Kernel) -> EditStep:
    return EditStep(kernel.get("platform.reasoning", ReasoningRuntime))
