"""What Understand > Brand hands on: how the brand looks and speaks."""

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema, MediaKey


class BrandColour(FrozenSchema):
    name: str
    hex: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")


class BrandKit(FrozenSchema):
    name: str
    voice: tuple[str, ...] = Field(description="Tone words, like 'warm', 'dry', 'expert'.")
    says: tuple[str, ...] = Field(default=(), description="Phrases and words the brand uses.")
    never_says: tuple[str, ...] = Field(default=(), description="Words and claims it avoids.")
    colours: tuple[BrandColour, ...] = ()
    fonts: tuple[str, ...] = ()
    logo: MediaKey | None = None
    tagline: str | None = None
