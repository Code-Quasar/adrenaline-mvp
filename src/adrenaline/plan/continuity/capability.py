"""Plan > Continuity: who looks how, and which scenes continue from the one before.

The looks it fixes here are what Make draws each person's keyframe from, so
the same person appears in every scene.
"""

from adrenaline.kernel.factory import Kernel
from adrenaline.plan.continuity.schemas import Continuity, ContinuityBrief, Identity
from adrenaline.platform.reasoning.capability import (
    Local,
    ReasoningRuntime,
    ReasoningStep,
    read_prompt,
)


class ContinuityStep(ReasoningStep[ContinuityBrief, Continuity]):
    version = "plan.continuity/2"
    expected_output_tokens = 2000
    system = read_prompt(__file__, "system.md")
    skills = ("art-direction/references/casting-and-performance.md",)
    local = frozenset({Local.CULTURE})

    def prompt(self, brief: ContinuityBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: ContinuityBrief) -> Continuity:
        return Continuity(
            identities=tuple(
                Identity(person=person, look="Simulated in plan mode: no model chose the look.")
                for person in brief.people
            )
        )


def build(kernel: Kernel) -> ContinuityStep:
    return ContinuityStep(kernel.get("platform.reasoning", ReasoningRuntime))
