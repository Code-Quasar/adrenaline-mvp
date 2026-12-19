"""Decide > Style: the look every image and clip shares."""

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema, MediaKey


class Style(FrozenSchema):
    look: str = Field(description="The visual idea in a line: 'bright, handheld, phone-shot UGC'.")
    palette: tuple[str, ...] = ()
    camera: str = Field(description="Lens, framing habits and movement.")
    grade: str | None = None
    references: tuple[MediaKey, ...] = Field(
        default=(), description="Images whose style is passed through to the image model."
    )
