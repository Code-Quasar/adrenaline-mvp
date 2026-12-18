"""Pieces shared by the Gemini Interactions adapters (Omni, Nano Banana).

Request contracts are plain frozen data, stored with every attempt and
fingerprinted. Results carry billed usage as the provider reported it.
"""

import hashlib
import json
from dataclasses import dataclass
from typing import Literal

from google.genai.interactions import Interaction
from pydantic import BaseModel, ConfigDict

from adrenaline.foundation.errors import ProviderError
from adrenaline.foundation.google.errors import translate_google_error


class FrozenRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    def fingerprint(self) -> str:
        """Identity of the work: same fingerprint, same request, same model."""
        identity = self.model_dump(mode="json")
        for image in identity.get("images", []):
            del image["path"]  # where a file sits does not change the work
        canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


class ImageInput(BaseModel):
    """An input image, identified by its content."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    role: Literal["first_frame", "reference"]
    path: str
    mime_type: str
    sha256: str


@dataclass(frozen=True, slots=True)
class JobUsage:
    input_tokens: int
    output_tokens_by_modality: dict[str, int]
    total_output_tokens: int


def usage_of(interaction: Interaction) -> JobUsage | None:
    usage = interaction.usage
    if usage is None:
        return None
    return JobUsage(
        input_tokens=usage.total_input_tokens or 0,
        output_tokens_by_modality={
            str(m.modality).lower(): m.tokens or 0 for m in usage.output_tokens_by_modality or []
        },
        total_output_tokens=usage.total_output_tokens or 0,
    )


def errors_of(interaction: Interaction) -> tuple[str, ...]:
    return tuple(f"{e.code}: {e.message}" for e in interaction.errors or [])


def translate(error: Exception, *, billable: bool) -> ProviderError | Exception:
    return translate_google_error(error, billable=billable) or error
