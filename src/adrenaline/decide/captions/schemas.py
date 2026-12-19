"""Decide > Text and captions."""

from adrenaline.kernel.contract import FrozenSchema


class Captions(FrozenSchema):
    burn_in: bool
    style: str | None = None
    language: str | None = None
