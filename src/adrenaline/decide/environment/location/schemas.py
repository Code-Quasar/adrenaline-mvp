"""Decide > Environment > Location: where the ad takes place."""

from adrenaline.kernel.contract import FrozenSchema


class Location(FrozenSchema):
    place: str
    details: str | None = None
