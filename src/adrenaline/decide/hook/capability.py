"""Decide > Hook: the first seconds, written for the strategy's angle and segment."""

from adrenaline.decide import checks
from adrenaline.decide.hook.schemas import Hook, HookBrief, HookKind
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)


class HookStep(ReasoningStep[HookBrief, Hook]):
    version = "decide.hook/2"
    expected_output_tokens = 1500
    system = read_prompt(__file__, "system.md")
    skills = ("creative-strategy/references/hooks.md",)
    local = frozenset({Local.LANGUAGE, Local.CULTURE})

    def prompt(self, brief: HookBrief) -> str:
        return brief.model_dump_json(indent=2)

    def review(self, brief: HookBrief, answer: Hook) -> tuple[str, ...]:
        source = checks.source_text(brief.understanding)
        return (
            *checks.ungrounded("hook line", answer.line, source),
            *checks.text_in_frame(
                "hook visual", answer.visual, checks.printed(brief.understanding)
            ),
            *checks.fits_time("hook line", answer.line, answer.seconds),
        )

    def example(self, brief: HookBrief) -> Hook:
        return Hook(
            kind=HookKind.DEMO,
            line=None,
            visual=f"Simulated in plan mode: {brief.understanding.product.name}, close up.",
            seconds=2,
        )


def build(kernel: Kernel) -> HookStep:
    return HookStep(kernel.get("platform.reasoning", ReasoningRuntime))
