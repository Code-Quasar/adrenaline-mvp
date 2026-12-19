"""Decide > Product shots: how the product is shown so it stays exact and sells."""

from adrenaline.decide.direction import DirectionBrief
from adrenaline.decide.product_shots.schemas import ProductShot, ProductShots, ShotKind
from adrenaline.kernel.factory import Kernel
from adrenaline.platform.reasoning.capability import ReasoningRuntime, ReasoningStep, read_prompt


class ProductShotsStep(ReasoningStep[DirectionBrief, ProductShots]):
    version = "decide.product_shots/1"
    expected_output_tokens = 2000
    system = read_prompt(__file__, "system.md")
    skills = ("art-direction/references/product-presentation.md",)

    def prompt(self, brief: DirectionBrief) -> str:
        return brief.model_dump_json(indent=2, exclude_none=True)

    def example(self, brief: DirectionBrief) -> ProductShots:
        return ProductShots(
            shots=(
                ProductShot(
                    id="hero",
                    kind=ShotKind.HERO,
                    description=f"Simulated in plan mode: {brief.understanding.product.name}.",
                ),
            )
        )


def build(kernel: Kernel) -> ProductShotsStep:
    return ProductShotsStep(kernel.get("platform.reasoning", ReasoningRuntime))
