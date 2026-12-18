"""Versioned provider prices and cost estimation.

Costs are internal provider spend in USD, computed with `Decimal`. Every cost
names the price entries it used, so it stays explainable after prices change.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from importlib import resources
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from adrenaline.core import trace
from adrenaline.foundation.catalog import ImageLimits, ModelCatalog, ModelSpec, VideoLimits

_MILLION = Decimal(1_000_000)
_MICRO_USD = Decimal("0.000001")


class BillingUnit(StrEnum):
    INPUT_TOKENS = "input_tokens"
    CACHED_INPUT_TOKENS = "cached_input_tokens"
    OUTPUT_TOKENS = "output_tokens"  # text, including thinking
    OUTPUT_IMAGE_TOKENS = "output_image_tokens"
    OUTPUT_VIDEO_TOKENS = "output_video_tokens"


class PriceEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    model_id: str = Field(alias="model")
    unit: BillingUnit
    usd_per_million: Decimal = Field(gt=0)
    effective_from: date
    source: HttpUrl

    @property
    def version(self) -> str:
        return f"{self.model_id}:{self.unit}:{self.effective_from.isoformat()}"


class MissingPriceError(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class CostLine:
    price: PriceEntry
    quantity: int
    usd: Decimal


@dataclass(frozen=True, slots=True)
class Cost:
    lines: tuple[CostLine, ...]

    @property
    def usd(self) -> Decimal:
        return sum((line.usd for line in self.lines), Decimal(0))

    @property
    def price_versions(self) -> tuple[str, ...]:
        return tuple(line.price.version for line in self.lines)


class _PricingFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    prices: tuple[PriceEntry, ...]


class PricingCatalog:
    def __init__(self, entries: tuple[PriceEntry, ...], catalog: ModelCatalog) -> None:
        seen: set[str] = set()
        for entry in entries:
            catalog.get(entry.model_id)  # unknown models fail at load, not at billing
            if entry.version in seen:
                raise ValueError(f"duplicate price entry {entry.version}")
            seen.add(entry.version)
        self._entries = sorted(entries, key=lambda e: e.effective_from, reverse=True)

    @classmethod
    def from_yaml(cls, text: str, catalog: ModelCatalog) -> PricingCatalog:
        return cls(_PricingFile.model_validate(yaml.safe_load(text)).prices, catalog)

    @classmethod
    def load(cls, catalog: ModelCatalog, path: Path | None = None) -> PricingCatalog:
        if path is not None:
            return cls.from_yaml(path.read_text(encoding="utf-8"), catalog)
        text = resources.files(__package__).joinpath("pricing.yaml").read_text(encoding="utf-8")
        return cls.from_yaml(text, catalog)

    @property
    def entries(self) -> tuple[PriceEntry, ...]:
        return tuple(self._entries)

    def price(self, model_id: str, unit: BillingUnit, on: date) -> PriceEntry:
        for entry in self._entries:
            if entry.model_id == model_id and entry.unit == unit and entry.effective_from <= on:
                return entry
        raise MissingPriceError(f"no {unit} price for {model_id} on {on.isoformat()}")

    def cost(self, model_id: str, usage: Mapping[BillingUnit, int], on: date) -> Cost:
        lines: list[CostLine] = []
        for unit, quantity in usage.items():
            if quantity < 0:
                raise ValueError(f"negative {unit}")
            if quantity == 0:
                continue
            price = self.price(model_id, unit, on)
            usd = (price.usd_per_million * quantity / _MILLION).quantize(_MICRO_USD, ROUND_HALF_UP)
            lines.append(CostLine(price=price, quantity=quantity, usd=usd))
        cost = Cost(tuple(lines))
        trace.event(
            "pricing",
            "cost",
            model=model_id,
            on=on,
            usd=cost.usd,
            lines=[
                {
                    "unit": line.price.unit,
                    "quantity": line.quantity,
                    "usd_per_million": line.price.usd_per_million,
                    "usd": line.usd,
                }
                for line in lines
            ],
            price_versions=cost.price_versions,
        )
        return cost


def video_output_usage(spec: ModelSpec, seconds: int, resolution: str) -> dict[BillingUnit, int]:
    """Billed output for one generated clip, from the model's tokens-per-second rate."""
    if not isinstance(spec.limits, VideoLimits):
        raise ValueError(f"{spec.id} does not generate video")
    limits = spec.limits
    if not limits.duration_s.contains(seconds):
        raise ValueError(f"{seconds}s is outside {spec.id}'s clip range")
    if resolution not in limits.output_tokens_per_second:
        raise ValueError(f"{spec.id} does not support {resolution}")
    return {BillingUnit.OUTPUT_VIDEO_TOKENS: seconds * limits.output_tokens_per_second[resolution]}


def image_output_usage(spec: ModelSpec, image_size: str, count: int = 1) -> dict[BillingUnit, int]:
    """Billed output for `count` generated images of one size."""
    if not isinstance(spec.limits, ImageLimits):
        raise ValueError(f"{spec.id} does not generate images")
    if image_size not in spec.limits.output_tokens_per_image:
        raise ValueError(f"{spec.id} does not support {image_size}")
    if count < 1:
        raise ValueError("count must be positive")
    return {
        BillingUnit.OUTPUT_IMAGE_TOKENS: count * spec.limits.output_tokens_per_image[image_size]
    }
