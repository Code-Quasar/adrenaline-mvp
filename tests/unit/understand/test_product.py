import pytest
from pydantic import ValidationError

from adrenaline.kernel.testing import offline_kernel
from adrenaline.understand.product.capability import ProductStep
from adrenaline.understand.product.schemas import ProductSource


def step() -> ProductStep:
    return offline_kernel().get("understand.product", ProductStep)


def test_asks_for_a_grounded_profile_from_the_source() -> None:
    request = (
        step()
        .quote(
            ProductSource(
                text="Pocket Blender. Cordless, USB-C, 380 ml. $39.", name="Pocket Blender"
            )
        )
        .request
    )
    assert "Never invent" in request.system
    assert request.prompt.startswith("Product name: Pocket Blender")
    assert "380 ml" in request.prompt
    assert request.schema_name == "ProductProfile"
    assert request.compiler_version == "understand.product/1"


def test_a_source_needs_real_text() -> None:
    with pytest.raises(ValidationError):
        ProductSource(text="blender")


def test_built_offline_but_only_simulates() -> None:
    assert not step().live
