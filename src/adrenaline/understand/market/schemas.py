"""What Understand > Market hands on: where the ad runs and the rules there."""

from enum import StrEnum

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class Platform(StrEnum):
    TIKTOK = "tiktok"
    INSTAGRAM_REELS = "instagram_reels"
    INSTAGRAM_FEED = "instagram_feed"
    FACEBOOK_FEED = "facebook_feed"
    YOUTUBE_SHORTS = "youtube_shorts"
    SNAPCHAT = "snapchat"


class MarketProfile(FrozenSchema):
    country: str = Field(description="ISO 3166-1 alpha-2, like 'FR'.", min_length=2, max_length=2)
    language: str = Field(description="BCP 47, like 'fr-FR'.")
    currency: str = Field(description="ISO 4217, like 'EUR'.", min_length=3, max_length=3)
    platforms: tuple[Platform, ...] = Field(min_length=1)
    cultural_notes: tuple[str, ...] = ()
    claim_rules: tuple[str, ...] = Field(
        default=(), description="Claims the law or the platforms restrict here (health, finance)."
    )
