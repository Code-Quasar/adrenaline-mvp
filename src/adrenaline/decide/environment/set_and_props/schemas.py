"""Decide > Environment > Set and props: what is in the frame besides the product."""

from adrenaline.kernel.contract import FrozenSchema


class SetAndProps(FrozenSchema):
    props: tuple[str, ...] = ()
    dressing: str | None = None
