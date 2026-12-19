"""Decide > Format: the kind of ad and its length."""

from enum import StrEnum

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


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
