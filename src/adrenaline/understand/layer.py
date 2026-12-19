"""The Understand branch as a layer: the merchant's material in, an `Understanding` out.

Today one step thinks here, Product. The other sections are taken from what
the merchant gave (the market they sell in, their brand kit) until their own
steps exist; audience and references stay empty. Each new step replaces a
section the merchant had to give, without changing what the layer hands on.
"""

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema, MediaKey
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.layer import Layer, Run
from adrenaline.understand.brand.schemas import BrandKit
from adrenaline.understand.handoff import Understanding
from adrenaline.understand.market.schemas import MarketProfile
from adrenaline.understand.product.capability import ProductStep
from adrenaline.understand.product.schemas import ProductSource


class Material(FrozenSchema):
    """What the merchant gives the engine to understand."""

    product: ProductSource
    product_photos: tuple[MediaKey, ...] = Field(
        default=(), description="Photos of the real product, already uploaded."
    )
    market: MarketProfile = Field(description="Where the ad runs; given until Market can find it.")
    brand: BrandKit | None = None
    duration_s: int | None = Field(
        default=None, ge=5, le=90, description="How long the merchant wants the ad, if they said."
    )


class UnderstandLayer(Layer[Material, Understanding]):
    branch = "understand"

    def __init__(self, product: ProductStep) -> None:
        self._product = product

    async def run(self, run: Run, given: Material) -> Understanding:
        profile = await run.step(self._product, given.product)
        return Understanding(
            product=profile,
            product_photos=given.product_photos,
            market=given.market,
            brand=given.brand,
            duration_s=given.duration_s,
        )


def build(kernel: Kernel) -> UnderstandLayer:
    return UnderstandLayer(kernel.get("understand.product", ProductStep))
