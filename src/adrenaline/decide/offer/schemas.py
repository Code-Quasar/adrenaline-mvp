"""Decide > Offer: what the viewer is asked to do, and why now."""

from adrenaline.kernel.contract import FrozenSchema


class Offer(FrozenSchema):
    text: str | None
    cta: str
    urgency: str | None = None
