"""Decide > Hook: the first seconds, which decide whether anyone watches the rest."""

from enum import StrEnum

from pydantic import Field

from adrenaline.decide.strategy.schemas import Strategy
from adrenaline.kernel.contract import FrozenSchema
from adrenaline.understand.handoff import Understanding


class HookKind(StrEnum):
    QUESTION = "question"
    BOLD_CLAIM = "bold_claim"
    PROBLEM = "problem"
    DEMO = "demo"
    PATTERN_INTERRUPT = "pattern_interrupt"
    SOCIAL_PROOF = "social_proof"
    BEFORE_AFTER = "before_after"


class Hook(FrozenSchema):
    kind: HookKind
    line: str | None = Field(description="What is said or shown as text; null for a silent hook.")
    visual: str = Field(description="What the viewer sees in the first seconds.")
    seconds: float = Field(gt=0, le=3, description="How long the hook lasts.")


class HookBrief(FrozenSchema):
    """What the opening is written from: the product and the strategy."""

    understanding: Understanding
    strategy: Strategy
