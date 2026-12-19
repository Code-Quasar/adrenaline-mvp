import pytest
from pydantic import ValidationError

from adrenaline.platform.catalog.capability import (
    Capability,
    Modality,
    ModelCatalog,
    UnknownModelError,
    VideoLimits,
)


@pytest.fixture(scope="module")
def catalog() -> ModelCatalog:
    return ModelCatalog.load()


def test_shipped_catalog_loads(catalog: ModelCatalog) -> None:
    assert {m.id for m in catalog} == {
        "featherless/deepseek-v4-pro",
        "google/gemini-3.8-flash",
        "google/gemini-4-hydrogen",
        "google/gemini-4-neon",
        "google/gemini-nano-banana-2.1",
        "google/gemini-nano-banana-3",
        "google/gemini-omni-1.2-flash",
    }


def test_omni_limits_are_typed_and_honest(catalog: ModelCatalog) -> None:
    omni = catalog.get("google/gemini-omni-1.2-flash")
    assert isinstance(omni.limits, VideoLimits)
    assert Modality.AUDIO not in omni.inputs
    assert not omni.limits.supports_voice_editing
    assert omni.limits.duration_s.contains(15)
    assert not omni.limits.duration_s.contains(16)
    assert omni.limits.output_tokens_per_second["720p"] == 5792


def test_capability_lookup(catalog: ModelCatalog) -> None:
    reasoning = {m.id for m in catalog.with_capability(Capability.REASONING)}
    assert reasoning == {
        "featherless/deepseek-v4-pro",
        "google/gemini-3.8-flash",
        "google/gemini-4-hydrogen",
        "google/gemini-4-neon",
    }


def test_unknown_model(catalog: ModelCatalog) -> None:
    with pytest.raises(UnknownModelError):
        catalog.get("google/does-not-exist")


VIDEO_MODEL = """
models:
  - id: acme/clip-1
    provider: acme
    api_model: clip-1
    display_name: Clip
    docs_url: https://example.com/clip
    capabilities: [audiovisual_generation]
    inputs: [text]
    outputs: [video]
    max_concurrency: 1
    limits:
      kind: video
      duration_s: {min: 3, max: 8}
      first_last_frame_max_s: 8
      aspect_ratios: ["9:16"]
      resolutions: [720p, 1080p]
      native_resolution: 720p
      upscaled_resolutions: [1080p]
      max_reference_images: 1
      max_characters: 1
      max_reference_images_per_character: 1
      reference_videos_up_to_10s: 0
      reference_videos_over_10s: 0
      reference_video_max_s: 0
      extension_step_s: {min: 3, max: 8}
      extension_total_max_s: 8
      supports_audio_input: false
      supports_voice_editing: false
      stateful_edit_requires_store: false
      output_tokens_per_second: {720p: 100}
"""


def test_catalog_rejects_rates_missing_for_a_resolution() -> None:
    with pytest.raises(ValidationError, match="output_tokens_per_second"):
        ModelCatalog.from_yaml(VIDEO_MODEL)


def test_catalog_rejects_mismatched_id() -> None:
    bad = VIDEO_MODEL.replace("id: acme/clip-1", "id: acme/other").replace(
        "{720p: 100}", "{720p: 100, 1080p: 150}"
    )
    with pytest.raises(ValidationError, match="provider"):
        ModelCatalog.from_yaml(bad)
