"""The model catalog: what each foundation model can do, as data.

A model's distinctive limits are typed per kind (reasoning, image, video)
instead of being flattened into one lowest-common-denominator shape.
"""

from collections.abc import Iterator, Mapping
from enum import StrEnum
from importlib import resources
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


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


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SecondsRange(_Frozen):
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


class ReasoningLimits(_Frozen):
    kind: Literal["reasoning"]
    context_window_tokens: int = Field(gt=0)
    default_max_output_tokens: int = Field(gt=0)


class ImageLimits(_Frozen):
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


class VideoLimits(_Frozen):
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


class ModelSpec(_Frozen):
    id: str = Field(pattern=r"^[a-z0-9-]+/[a-z0-9.-]+$")
    provider: str
    api_model: str
    display_name: str
    docs_url: HttpUrl
    capabilities: frozenset[Capability]
    inputs: frozenset[Modality]
    outputs: frozenset[Modality]
    max_concurrency: int = Field(gt=0)
    limits: Limits

    @model_validator(mode="after")
    def _id_matches_provider(self) -> Self:
        if self.id != f"{self.provider}/{self.api_model}":
            raise ValueError("id must be '<provider>/<api_model>'")
        return self


class UnknownModelError(LookupError):
    pass


class _CatalogFile(_Frozen):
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
