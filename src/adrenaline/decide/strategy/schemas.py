"""Decide > Strategy: what this ad must achieve, for whom, and on which angle."""

from enum import StrEnum

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema
from adrenaline.understand.audience.schemas import Awareness
from adrenaline.understand.handoff import Understanding


class Objective(StrEnum):
    AWARENESS = "awareness"
    CONSIDERATION = "consideration"
    CONVERSION = "conversion"
    RETARGETING = "retargeting"


class Strategy(FrozenSchema):
    objective: Objective
    segment: str = Field(description="The audience segment this ad speaks to.")
    awareness: Awareness
    angle: str = Field(description="The one idea the ad is built on.")
    key_message: str
    reasons_to_believe: tuple[str, ...] = Field(min_length=1)


class StrategyBrief(FrozenSchema):
    """What the strategist is given: everything Understand found."""

    understanding: Understanding
