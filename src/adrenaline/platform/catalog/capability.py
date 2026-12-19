"""The model catalog: what each foundation model can do, as data.

A model's distinctive limits are typed per kind (reasoning, image, video)
instead of being flattened into one lowest-common-denominator shape.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from importlib import resources
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import Field, HttpUrl, model_validator

from adrenaline.kernel.contract import FrozenSchema
from adrenaline.kernel.factory import Kernel


class Capability(StrEnum):
    REASONING = "reasoning"
    FUNCTION_CALLING = "function_calling"
    STRUCTURED_OUTPUT = "structured_output"
    MEDIA_UNDERSTANDING = "media_understanding"
    IMAGE_GENERATION = "image_generation"
    IMAGE_EDITING = "image_editing"
    AUDIOVISUAL_GENERATION = "audiovisual_generation"
    VIDEO_EDITING = "video_editing"
    VIDEO_EXTENSION = "video_extension"


class Modality(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"
    DOCUMENT = "document"


class SecondsRange(FrozenSchema):
    min: int = Field(gt=0)
    max: int = Field(gt=0)
    default: int | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.min > self.max:
            raise ValueError("min exceeds max")
        if self.default is not None and not self.min <= self.default <= self.max:
            raise ValueError("default outside range")
        return self

    def contains(self, seconds: float) -> bool:
        return self.min <= seconds <= self.max


class ReasoningLimits(FrozenSchema):
    kind: Literal["reasoning"]
    context_window_tokens: int = Field(gt=0)
    default_max_output_tokens: int = Field(gt=0)
    # From least to most thinking; empty when the model takes no thinking level.
    thinking_levels: tuple[str, ...] = ()


class ImageLimits(FrozenSchema):
    kind: Literal["image"]
    aspect_ratios: tuple[str, ...]
    image_sizes: tuple[str, ...]
    max_reference_images: int
    max_object_references: int
    max_character_references: int
    output_tokens_per_image: Mapping[str, int]

    @model_validator(mode="after")
    def _tokens_for_every_size(self) -> Self:
        if set(self.output_tokens_per_image) != set(self.image_sizes):
            raise ValueError("output_tokens_per_image must cover exactly image_sizes")
        return self


class VideoLimits(FrozenSchema):
    kind: Literal["video"]
    duration_s: SecondsRange
    first_last_frame_max_s: int
    aspect_ratios: tuple[str, ...]
    resolutions: tuple[str, ...]
    native_resolution: str
    upscaled_resolutions: tuple[str, ...]
    max_reference_images: int
    max_characters: int
    max_reference_images_per_character: int
    reference_videos_up_to_10s: int
    reference_videos_over_10s: int
    reference_video_max_s: int
    extension_step_s: SecondsRange
    extension_total_max_s: int
    supports_audio_input: bool
    supports_voice_editing: bool
    stateful_edit_requires_store: bool
    output_tokens_per_second: Mapping[str, int]

    @model_validator(mode="after")
    def _consistent_resolutions(self) -> Self:
        if set(self.output_tokens_per_second) != set(self.resolutions):
            raise ValueError("output_tokens_per_second must cover exactly resolutions")
        if self.native_resolution not in self.resolutions:
            raise ValueError("native_resolution must be one of resolutions")
        if not set(self.upscaled_resolutions) <= set(self.resolutions):
            raise ValueError("upscaled_resolutions must be among resolutions")
        return self


type Limits = Annotated[ReasoningLimits | ImageLimits | VideoLimits, Field(discriminator="kind")]


class ModelSpec(FrozenSchema):
    id: str = Field(pattern=r"^[a-z0-9-]+/[a-z0-9.-]+$")
    provider: str
    api_model: str
    # The name the endpoint expects, when it differs from api_model (like 'org/Model-Name').
    api_name: str | None = None
    display_name: str
    docs_url: HttpUrl
    capabilities: frozenset[Capability]
    inputs: frozenset[Modality]
    outputs: frozenset[Modality]
    max_concurrency: int = Field(gt=0)
    # The project's quota of requests a minute, when it is lower than concurrency allows.
    requests_per_minute: int | None = Field(default=None, gt=0)
    limits: Limits

    @model_validator(mode="after")
    def _id_matches_provider(self) -> Self:
        if self.id != f"{self.provider}/{self.api_model}":
            raise ValueError("id must be '<provider>/<api_model>'")
        return self

    @property
    def endpoint_name(self) -> str:
        return self.api_name or self.api_model


class UnknownModelError(LookupError):
    pass


class _CatalogFile(FrozenSchema):
    models: tuple[ModelSpec, ...]


class ModelCatalog:
    def __init__(self, models: tuple[ModelSpec, ...]) -> None:
        by_id = {m.id: m for m in models}
        if len(by_id) != len(models):
            raise ValueError("duplicate model ids in catalog")
        self._models = by_id

    @classmethod
    def from_yaml(cls, text: str) -> ModelCatalog:
        return cls(_CatalogFile.model_validate(yaml.safe_load(text)).models)

    @classmethod
    def load(cls, path: Path | None = None) -> ModelCatalog:
        if path is not None:
            return cls.from_yaml(path.read_text(encoding="utf-8"))
        text = resources.files(__package__).joinpath("catalog.yaml").read_text(encoding="utf-8")
        return cls.from_yaml(text)

    def get(self, model_id: str) -> ModelSpec:
        try:
            return self._models[model_id]
        except KeyError:
            raise UnknownModelError(model_id) from None

    def with_capability(self, capability: Capability) -> list[ModelSpec]:
        return [m for m in self._models.values() if capability in m.capabilities]

    def __iter__(self) -> Iterator[ModelSpec]:
        return iter(self._models.values())

    def __len__(self) -> int:
        return len(self._models)


class BillingUnit(StrEnum):
    INPUT_TOKENS = "input_tokens"
    CACHED_INPUT_TOKENS = "cached_input_tokens"
    OUTPUT_TOKENS = "output_tokens"  # text, including thinking
    OUTPUT_IMAGE_TOKENS = "output_image_tokens"
    OUTPUT_VIDEO_TOKENS = "output_video_tokens"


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


@dataclass(frozen=True, slots=True)
class JobUsage:
    """What a provider reports it billed for one job."""

    input_tokens: int
    output_tokens_by_modality: dict[str, int]
    total_output_tokens: int


@dataclass(frozen=True, slots=True)
class Quote[R]:
    """What a feature will send and the billable units it expects, before pricing."""

    model: ModelSpec
    request: R
    units: Mapping[BillingUnit, int]


def build(kernel: Kernel) -> ModelCatalog:
    return ModelCatalog.load()
