"""Cost middleware: versioned provider prices, the estimate before a call, the cost after.

Costs are internal provider spend in USD, computed with `Decimal`. Every cost
names the price entries it used, so it stays explainable after prices change.
Features only say what they will send and its billable units (a `Quote`);
pricing it, and pricing what the provider reports afterwards, happens here.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from importlib import resources
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import ConfigDict, Field, HttpUrl

from adrenaline.core import trace
from adrenaline.kernel.contract import FrozenRequest, FrozenSchema
from adrenaline.kernel.factory import Engine
from adrenaline.kernel.pipeline import Call, Middleware
from adrenaline.platform.catalog.capability import (
    BillingUnit,
    JobUsage,
    ModelCatalog,
    ModelSpec,
    Quote,
)

_MILLION = Decimal(1_000_000)
_MICRO_USD = Decimal("0.000001")


class PriceEntry(FrozenSchema):
    model_config = ConfigDict(populate_by_name=True)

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


class _PricingFile(FrozenSchema):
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


# Output modalities billed at their own rate; everything else at the text rate.
_MODALITY_UNITS = {
    "video": BillingUnit.OUTPUT_VIDEO_TOKENS,
    "image": BillingUnit.OUTPUT_IMAGE_TOKENS,
}


@dataclass(frozen=True, slots=True)
class Estimate[R: FrozenRequest]:
    model: ModelSpec
    request: R
    cost: Cost

    @property
    def usd(self) -> Decimal:
        return self.cost.usd


def estimate_of(call: Call) -> Estimate[Any]:
    """The estimate this middleware put on the call."""
    estimate: object = call.estimate
    if not isinstance(estimate, Estimate):
        raise RuntimeError("the cost middleware did not price this call")
    return cast(Estimate[Any], estimate)


def today() -> date:
    return datetime.now(UTC).date()


class CostMiddleware(Middleware):
    """Prices the feature's quote before the call, and its reported usage after."""

    def __init__(self, pricing: PricingCatalog) -> None:
        self.pricing = pricing

    def estimate[R: FrozenRequest](self, quote: Quote[R], *, on: date | None = None) -> Estimate[R]:
        cost = self.pricing.cost(quote.model.id, quote.units, on or today())
        return Estimate(model=quote.model, request=quote.request, cost=cost)

    def actual(self, model_id: str, usage: JobUsage) -> Cost:
        units: dict[BillingUnit, int] = {BillingUnit.INPUT_TOKENS: usage.input_tokens}
        rated = 0
        for modality, unit in _MODALITY_UNITS.items():
            tokens = usage.output_tokens_by_modality.get(modality, 0)
            units[unit] = tokens
            rated += tokens
        # The rest (text, thinking) at the text rate. The raw breakdown is
        # stored by the ledger so this split can be reconciled with the invoice.
        units[BillingUnit.OUTPUT_TOKENS] = max(usage.total_output_tokens - rated, 0)
        return self.pricing.cost(model_id, units, today())

    async def quote(self, call: Call) -> None:
        if call.resuming or call.brief is None:
            return
        call.estimate = self.estimate(call.work.quote(call.brief))
        call.model_id = call.estimate.model.id

    async def send(self, call: Call) -> None:
        def price(usage: JobUsage) -> Cost:
            if call.model_id is None:
                raise RuntimeError("the ledger did not say which model ran")
            return self.actual(call.model_id, usage)

        call.price = price


def build(engine: Engine) -> CostMiddleware:
    return CostMiddleware(PricingCatalog.load(engine.get("platform.catalog", ModelCatalog)))
