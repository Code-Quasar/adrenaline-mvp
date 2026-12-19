"""Decide > Script: the ad beat by beat, from the strategy, the format and the hook.

The words follow the copywriting expertise; claims come only from the product
profile. People are described in each beat's action and cast later.
"""

from adrenaline.decide import checks
from adrenaline.decide.script.schemas import Beat, Purpose, Script, ScriptBrief
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)

# The call to action plan mode ends on, in seconds.
EXAMPLE_CTA_S = 3.0


class ScriptStep(ReasoningStep[ScriptBrief, Script]):
    version = "decide.script/2"
    expected_output_tokens = 3000
    system = read_prompt(__file__, "system.md")
    skills = (
        "copywriting",
        "copywriting/references/spoken-script.md",
        "copywriting/references/on-screen-text.md",
    )
    local = frozenset({Local.LANGUAGE, Local.CULTURE})

    def prompt(self, brief: ScriptBrief) -> str:
        return (
            f"Write {brief.format.duration_s} seconds of {brief.format.kind.value} ad.\n\n"
            + brief.model_dump_json(indent=2)
        )

    def review(self, brief: ScriptBrief, answer: Script) -> tuple[str, ...]:
        understanding = brief.understanding
        source = checks.source_text(understanding)
        printed = checks.printed(understanding)
        problems: list[str] = []
        for beat in answer.beats:
            where = f"beat {beat.id}"
            problems += checks.ungrounded(f"{where} voiceover", beat.voiceover, source)
            problems += checks.ungrounded(f"{where} on-screen text", beat.on_screen_text, source)
            problems += checks.text_in_frame(f"{where} action", beat.action, printed)
            problems += checks.fits_time(where, beat.voiceover, beat.duration_s)
            problems += checks.title_fits(where, beat.on_screen_text, beat.voiceover)
        lines = [line for beat in answer.beats for line in (beat.voiceover, beat.on_screen_text)]
        problems += checks.one_address(understanding.market.language, lines)
        return tuple(problems)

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
