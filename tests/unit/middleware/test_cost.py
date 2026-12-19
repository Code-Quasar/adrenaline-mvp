from datetime import date
from decimal import Decimal

import pytest

from adrenaline.middleware.cost.capability import MissingPriceError, PricingCatalog
from adrenaline.platform.catalog.capability import (
    BillingUnit,
    ModelCatalog,
    image_output_usage,
    video_output_usage,
)

TODAY = date(2026, 12, 19)
OMNI = "google/gemini-omni-1.2-flash"
NANO = "google/gemini-nano-banana-2.1"


@pytest.fixture(scope="module")
def models() -> ModelCatalog:
    return ModelCatalog.load()


@pytest.fixture(scope="module")
def pricing(models: ModelCatalog) -> PricingCatalog:
    return PricingCatalog.load(models)


def test_every_model_has_input_and_output_prices(
    models: ModelCatalog, pricing: PricingCatalog
) -> None:
    for model in models:
        pricing.price(model.id, BillingUnit.INPUT_TOKENS, TODAY)


@pytest.mark.parametrize(
    ("seconds", "resolution", "usd"),
    [
        (10, "720p", "0.695040"),  # documented as ~$0.70
        (15, "720p", "1.042560"),  # documented as ~$1.04
        (10, "360p", "0.231720"),  # $0.023/s
        (10, "1080p", "1.042560"),  # $0.104/s
    ],
)
def test_omni_clip_cost_matches_documented_rates(
    models: ModelCatalog, pricing: PricingCatalog, seconds: int, resolution: str, usd: str
) -> None:
    usage = video_output_usage(models.get(OMNI), seconds, resolution)
    cost = pricing.cost(OMNI, usage, TODAY)
    assert cost.usd == Decimal(usd)
    assert cost.price_versions == (f"{OMNI}:output_video_tokens:2026-11-05",)


@pytest.mark.parametrize(
    ("size", "usd"), [("1K", "0.033600"), ("2K", "0.050400"), ("4K", "0.113400")]
)
def test_nano_banana_image_cost(
    models: ModelCatalog, pricing: PricingCatalog, size: str, usd: str
) -> None:
    cost = pricing.cost(NANO, image_output_usage(models.get(NANO), size), TODAY)
    assert cost.usd == Decimal(usd)


def test_clip_outside_model_limits_is_refused(models: ModelCatalog) -> None:
    with pytest.raises(ValueError, match="outside"):
        video_output_usage(models.get(OMNI), 16, "720p")
    with pytest.raises(ValueError, match="does not support"):
        video_output_usage(models.get(OMNI), 10, "8k")
    with pytest.raises(ValueError, match="does not generate video"):
        video_output_usage(models.get(NANO), 10, "720p")


def test_price_changes_apply_from_their_effective_date(models: ModelCatalog) -> None:
    pricing = PricingCatalog.from_yaml(
        """
prices:
  - model: google/gemini-4-hydrogen
    unit: input_tokens
    usd_per_million: "1.50"
    effective_from: 2026-11-12
    source: https://example.com/a
  - model: google/gemini-4-hydrogen
    unit: input_tokens
    usd_per_million: "1.00"
    effective_from: 2027-01-01
    source: https://example.com/b
""",
        models,
    )
    model = "google/gemini-4-hydrogen"
    usage = {BillingUnit.INPUT_TOKENS: 2_000_000}
    assert pricing.cost(model, usage, date(2026, 12, 31)).usd == Decimal("3.000000")
    assert pricing.cost(model, usage, date(2027, 1, 1)).usd == Decimal("2.000000")
    with pytest.raises(MissingPriceError):
        pricing.cost(model, usage, date(2026, 11, 11))


def test_prices_for_unknown_models_fail_at_load(models: ModelCatalog) -> None:
    with pytest.raises(LookupError):
        PricingCatalog.from_yaml(
            """
prices:
  - model: acme/unknown
    unit: input_tokens
    usd_per_million: "1"
    effective_from: 2026-01-01
    source: https://example.com
""",
            models,
        )
