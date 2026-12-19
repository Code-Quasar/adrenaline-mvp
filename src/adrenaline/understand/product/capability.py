"""Understand > Product: reads what the merchant gave and returns a `ProductProfile`.

One reasoning step, run through the middleware like any model call. The
profile is grounded: features, price and proof come only from the source, and
what is missing is listed in `unknowns` rather than invented, because a made-up
claim in an ad is a legal and trust problem.
"""

from adrenaline.kernel.factory import Engine
from adrenaline.platform.reasoning.capability import ReasoningRuntime, ReasoningStep, read_prompt
from adrenaline.understand.product.schemas import ProductProfile, ProductSource


class ProductStep(ReasoningStep[ProductSource, ProductProfile]):
    version = "understand.product/1"
    expected_output_tokens = 4000
    system = read_prompt(__file__, "system.md")

    def prompt(self, brief: ProductSource) -> str:
        lines = [
            f"Product name: {brief.name}" if brief.name else "",
            f"URL: {brief.url}" if brief.url else "",
        ]
        return "\n".join([*(line for line in lines if line), "Source:", brief.text.strip()])


def build(engine: Engine) -> ProductStep:
    return ProductStep(engine.get("platform.reasoning", ReasoningRuntime))
