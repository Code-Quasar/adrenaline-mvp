"""Decide > Format: the kind of ad and its length."""

from enum import StrEnum

from pydantic import Field

from adrenaline.decide.output.schemas import Output
from adrenaline.decide.strategy.schemas import Strategy
from adrenaline.kernel.contract import FrozenSchema
from adrenaline.understand.handoff import Understanding


class FormatKind(StrEnum):
    UGC_TESTIMONIAL = "ugc_testimonial"
    DEMO = "demo"
    PROBLEM_SOLUTION = "problem_solution"
    UNBOXING = "unboxing"
    BEFORE_AFTER = "before_after"
    LISTICLE = "listicle"
    FOUNDER_STORY = "founder_story"
    PRODUCT_SHOWCASE = "product_showcase"


class Format(FrozenSchema):
    kind: FormatKind
    duration_s: int = Field(ge=5, le=90)


class FormatBrief(FrozenSchema):
    """What the format is chosen from: the product, the strategy and where the ad runs."""

    understanding: Understanding
    strategy: Strategy
    output: Output
