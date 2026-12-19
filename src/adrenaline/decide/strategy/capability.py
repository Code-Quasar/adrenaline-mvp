"""Decide > Strategy: the objective, the segment and the one angle the ad is built on.

Grounded in Understand's findings and the creative-strategy expertise; reasons
to believe come only from the product profile.
"""

from adrenaline.decide import checks
from adrenaline.decide.strategy.schemas import Objective, Strategy, StrategyBrief
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)
from adrenaline.understand.audience.schemas import Awareness


class StrategyStep(ReasoningStep[StrategyBrief, Strategy]):
    version = "decide.strategy/2"
    expected_output_tokens = 3000
    system = read_prompt(__file__, "system.md")
    skills = ("creative-strategy", "creative-strategy/references/angles-and-awareness.md")
    local = frozenset({Local.CULTURE})

    def prompt(self, brief: StrategyBrief) -> str:
        return "What Understand found:\n" + brief.understanding.model_dump_json(indent=2)

    def review(self, brief: StrategyBrief, answer: Strategy) -> tuple[str, ...]:
        source = checks.source_text(brief.understanding)
        problems = checks.ungrounded("key message", answer.key_message, source)
        for n, reason in enumerate(answer.reasons_to_believe, 1):
            problems += checks.ungrounded(f"reason to believe {n}", reason, source)
        return tuple(problems)

    def example(self, brief: StrategyBrief) -> Strategy:
        return Strategy(
            objective=Objective.CONVERSION,
            segment="Simulated in plan mode: no model chose the segment.",
            awareness=Awareness.PROBLEM_AWARE,
            angle="Simulated in plan mode: no model chose the angle.",
            key_message=f"Simulated: {brief.understanding.product.one_line}",
            reasons_to_believe=("simulated in plan mode",),
        )


def build(kernel: Kernel) -> StrategyStep:
    return StrategyStep(kernel.get("platform.reasoning", ReasoningRuntime))
