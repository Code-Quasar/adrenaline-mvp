"""What Understand > Product hands on: the product as the rest of the engine sees it."""

from pydantic import Field

from adrenaline.kernel.contract import FrozenSchema


class ProductSource(FrozenSchema):
    """What the merchant gave us about the product."""

    text: str = Field(min_length=20, description="The product page or description, as text.")
    name: str | None = None
    url: str | None = None


class Benefit(FrozenSchema):
    benefit: str = Field(description="What the buyer gets, in the buyer's words.")
    from_feature: str = Field(description="The feature it follows from.")


class ProductLook(FrozenSchema):
    """How the product looks, so every generated image shows the same product."""

    shape: str
    colours: list[str]
    materials: list[str]
    distinctive_details: list[str] = Field(
        description="What makes it recognisable: logo placement, buttons, textures, packaging."
    )


class ProductProfile(FrozenSchema):
    name: str
    category: str
    one_line: str = Field(description="What it is and who it is for, in one sentence.")
    features: list[str] = Field(description="Facts stated in the source, nothing more.")
    benefits: list[Benefit]
    price: str | None = Field(description="As stated in the source, with currency; null if absent.")
    proof_points: list[str] = Field(
        description="Reviews, ratings, awards, guarantees or numbers stated in the source."
    )
    objections: list[str] = Field(description="Doubts a buyer would likely have before buying.")
    look: ProductLook
    unknowns: list[str] = Field(
        description="What an ad would need but the source does not say. Never guessed instead."
    )
