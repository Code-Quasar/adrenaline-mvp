"""Pieces shared by the Gemini Interactions adapters (Omni, Nano Banana).

Request contracts are plain frozen data, stored with every attempt and
fingerprinted. Results carry billed usage as the provider reported it.
"""

from typing import Literal

from google.genai.interactions import Interaction

from adrenaline.kernel.contract import FrozenSchema
from adrenaline.platform.catalog.capability import JobUsage
from adrenaline.platform.providers.errors import ProviderError
from adrenaline.platform.providers.google.errors import translate_google_error


class ImageInput(FrozenSchema):
    """An input image, identified by its content."""

    role: Literal["first_frame", "reference"]
    path: str
    mime_type: str
    sha256: str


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
