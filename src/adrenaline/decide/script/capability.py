"""Decide > Script: the ad beat by beat, from the strategy, the format and the hook.

The words follow the copywriting expertise; claims come only from the product
profile. People are described in each beat's action and cast later.
"""

from adrenaline.decide.script.schemas import Beat, Purpose, Script, ScriptBrief
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import ReasoningRuntime, ReasoningStep, read_prompt

# The call to action plan mode ends on, in seconds.
EXAMPLE_CTA_S = 3.0


class ScriptStep(ReasoningStep[ScriptBrief, Script]):
    version = "decide.script/1"
    expected_output_tokens = 3000
    system = read_prompt(__file__, "system.md")
    skills = (
        "copywriting",
        "copywriting/references/spoken-script.md",
        "copywriting/references/on-screen-text.md",
    )

    def prompt(self, brief: ScriptBrief) -> str:
        return (
            f"Write {brief.format.duration_s} seconds of {brief.format.kind.value} ad.\n\n"
            + brief.model_dump_json(indent=2)
        )

    def example(self, brief: ScriptBrief) -> Script:
        hook = brief.hook
        middle = max(brief.format.duration_s - hook.seconds - EXAMPLE_CTA_S, 1.0)
        return Script(
            beats=(
                Beat(
                    id="hook",
                    purpose=Purpose.HOOK,
                    action=hook.visual,
                    duration_s=hook.seconds,
                    on_screen_text=hook.line,
                ),
                Beat(
                    id="demo",
                    purpose=Purpose.DEMO,
                    duration_s=middle,
                    action=f"Simulated in plan mode: {brief.understanding.product.name} in use.",
                ),
                Beat(
                    id="cta",
                    purpose=Purpose.CTA,
                    duration_s=EXAMPLE_CTA_S,
                    action="Simulated in plan mode: the product and the call to action.",
                ),
            )
        )


def build(kernel: Kernel) -> ScriptStep:
    return ScriptStep(kernel.get("platform.reasoning", ReasoningRuntime))
