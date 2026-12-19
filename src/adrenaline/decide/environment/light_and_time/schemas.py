"""Decide > Environment > Light and time."""

from adrenaline.kernel.contract import FrozenSchema


class LightAndTime(FrozenSchema):
    time_of_day: str
    light: str
    weather: str | None = None
