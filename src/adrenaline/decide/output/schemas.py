"""Decide > Output: what files come out, for which platforms."""

from typing import Literal

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema
from adrenaline.understand.brand.schemas import BrandKit
from adrenaline.understand.market.schemas import MarketProfile, Platform

AspectRatio = Literal["9:16", "4:5", "1:1", "16:9"]


class EndCard(FrozenSchema):
    logo: bool = True
    text: str | None = None
    seconds: float = Field(default=2.0, ge=0, le=5)


class Output(FrozenSchema):
    platforms: tuple[Platform, ...] = Field(min_length=1)
    aspect_ratios: tuple[AspectRatio, ...] = Field(min_length=1)
    resolution: Literal["720p", "1080p", "4k"] = "1080p"
    end_card: EndCard | None = None


class OutputBrief(FrozenSchema):
    """Where the ad runs and whose brand it carries."""

    market: MarketProfile
    brand: BrandKit | None = None
