"""Decide > Voice: who speaks, and how."""

from enum import StrEnum

from adrenaline.kernel.contract import FrozenSchema


class Delivery(StrEnum):
    NONE = "none"  # text and music only
    VOICEOVER = "voiceover"
    ON_CAMERA = "on_camera"


class Voice(FrozenSchema):
    delivery: Delivery
    language: str
    style: str | None = None  # warm, upbeat, matter-of-fact...
    pace: str | None = None
    accent: str | None = None
    library_voice: str | None = None  # a voice picked from a voice library
