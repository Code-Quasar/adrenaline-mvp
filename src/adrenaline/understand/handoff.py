"""What Understand hands to Decide: everything known before any creative choice."""

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema, MediaKey
from adrenaline.understand.audience.schemas import Audience
from adrenaline.understand.brand.schemas import BrandKit
from adrenaline.understand.market.schemas import MarketProfile
from adrenaline.understand.product.schemas import ProductProfile
from adrenaline.understand.references.schemas import Reference


class Understanding(FrozenSchema):
    product: ProductProfile
    product_photos: tuple[MediaKey, ...] = Field(
        default=(), description="The real product, passed to every image of it."
    )
    market: MarketProfile
    brand: BrandKit | None = None
    audience: Audience | None = None
    references: tuple[Reference, ...] = ()
    duration_s: int | None = Field(
        default=None, ge=5, le=90, description="The ad length the merchant asked for, if any."
    )
