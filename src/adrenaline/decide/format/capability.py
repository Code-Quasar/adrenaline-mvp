"""Decide > Format: the kind of ad that carries the strategy, and its length."""

from adrenaline.decide.format.schemas import Format, FormatBrief, FormatKind
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)

# The length plan mode hands on: a common short-form length.
EXAMPLE_SECONDS = 15


class FormatStep(ReasoningStep[FormatBrief, Format]):
    version = "decide.format/1"
    expected_output_tokens = 1500
    system = read_prompt(__file__, "system.md")
    skills = ("creative-strategy/references/formats.md",)
    local = frozenset({Local.CULTURE})

    def prompt(self, brief: FormatBrief) -> str:
        return brief.model_dump_json(indent=2)

    def example(self, brief: FormatBrief) -> Format:
        return Format(kind=FormatKind.PRODUCT_SHOWCASE, duration_s=EXAMPLE_SECONDS)


def build(kernel: Kernel) -> FormatStep:
    return FormatStep(kernel.get("platform.reasoning", ReasoningRuntime))
