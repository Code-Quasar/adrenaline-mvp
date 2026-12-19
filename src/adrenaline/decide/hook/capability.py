"""Decide > Hook: the first seconds, written for the strategy's angle and segment."""

from adrenaline.decide.hook.schemas import Hook, HookBrief, HookKind
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import ReasoningRuntime, ReasoningStep, read_prompt


class HookStep(ReasoningStep[HookBrief, Hook]):
    version = "decide.hook/1"
    expected_output_tokens = 1500
    system = read_prompt(__file__, "system.md")
    skills = ("creative-strategy/references/hooks.md",)

    def prompt(self, brief: HookBrief) -> str:
        return brief.model_dump_json(indent=2)

    def example(self, brief: HookBrief) -> Hook:
        return Hook(
            kind=HookKind.DEMO,
            line=None,
            visual=f"Simulated in plan mode: {brief.understanding.product.name}, close up.",
            seconds=2,
        )


def build(kernel: Kernel) -> HookStep:
    return HookStep(kernel.get("platform.reasoning", ReasoningRuntime))
