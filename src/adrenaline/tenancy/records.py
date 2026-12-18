"""What the tenancy module accepts and returns across its boundary."""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from adrenaline.core.ids import BrandId, WorkspaceId

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# ISO 3166-1 alpha-2, BCP 47 (e.g. "aeb", "ar-TN", "fr"), ISO 4217.
MarketCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
LanguageTag = Annotated[
    str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$", max_length=35)
]
CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class BrandDraft(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: Name
    market: MarketCode
    language: LanguageTag
    currency: CurrencyCode


@dataclass(frozen=True, slots=True)
class BrandRecord:
    id: BrandId
    workspace_id: WorkspaceId
    name: str
    market: str
    language: str
    currency: str
    created_at: datetime
