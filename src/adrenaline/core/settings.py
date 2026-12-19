"""Process configuration, read from the environment (or a local `.env`).

Secrets are `SecretStr`, so they never appear in `repr`, logs or tracebacks
unless code explicitly calls `get_secret_value()`. Only the composition root
and provider construction should do that.
"""

from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DATABASE_SCHEME = "postgresql+psycopg://"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ADRENALINE_",
        env_file=".env",
        extra="ignore",
        frozen=True,
        validate_by_name=True,
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    database_url: SecretStr = Field(
        description=f"SQLAlchemy URL; must start with {_DATABASE_SCHEME}",
    )
    # Google models run on the Gemini platform in our own GCP project (not AI
    # Studio). Credentials come from a service-account file or, when unset,
    # Application Default Credentials (`gcloud auth application-default login`).
    gcp_project: str | None = Field(
        default=None,
        validation_alias=AliasChoices("ADRENALINE_GCP_PROJECT", "GOOGLE_CLOUD_PROJECT"),
    )
    gcp_location: str = "global"
    gcp_credentials_file: Path | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "ADRENALINE_GCP_CREDENTIALS_FILE", "GOOGLE_APPLICATION_CREDENTIALS"
        ),
    )
    # Where model inputs and outputs are exchanged with Google: gs://bucket[/prefix]
    gcp_bucket: str | None = None
    # One request waits for the whole generation: an Omni clip takes 35 s to over 2 min,
    # and a request given up on may still finish and be billed, unrecorded.
    model_request_timeout_ms: int = Field(default=600_000, gt=0)

    # Reasoning: `llm_model` is the catalog model every reasoning step runs on.
    # A Google model runs on the Gemini platform in our GCP project, with the
    # project and bucket below. Any other runs on an OpenAI-compatible endpoint
    # when the URL and key are set. Without its provider, reasoning steps are
    # quoted and simulated but never sent.
    llm_model: str = "google/gemini-4-hydrogen"
    # How hard Gemini thinks: low, medium, high (Google's default) or xhigh.
    # Thinking is billed as output, so it is most of a reasoning call's cost.
    llm_thinking_level: Literal["low", "medium", "high", "xhigh"] = "high"
    # Catalog models a reasoning step answers on, in order, when the one before has no
    # capacity (429): Gemini 4 is often refused to new pay-as-you-go projects.
    llm_fallback_models: tuple[str, ...] = ("google/gemini-3.8-flash",)
    # Where Gemini reasons, when not `gcp_location`: models are served per location
    # (global, us, eu), and one location's shared capacity can be full while another's
    # is not.
    llm_location: str | None = None
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout_s: float = Field(default=300.0, gt=0)

    # Sound effects come from Freesound when a key is set (freesound.org/apiv2/apply);
    # without it, ads are cut without effects.
    freesound_api_key: SecretStr | None = None

    media_root: Path = Path("var/media")
    # Licensed music the engine may score ads with: audio files and a library.yaml.
    music_library: Path = Path("var/library/music")
    # The Remotion editor that draws the edit (`npm install` in it once); without it,
    # or without Node, cuts are drawn with ffmpeg.
    editor_root: Path | None = Path("editor")
    # Most one console generation may cost; the server refuses anything above it.
    console_max_usd: Decimal = Field(default=Decimal("2.00"), gt=0)
    skills_root: Path = Path("skills")

    @field_validator("database_url")
    @classmethod
    def _require_psycopg_url(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith(_DATABASE_SCHEME):
            raise ValueError(f"database_url must start with {_DATABASE_SCHEME}")
        return value

    @field_validator("gcp_bucket")
    @classmethod
    def _require_gs_uri(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("gs://"):
            raise ValueError("gcp_bucket must look like gs://bucket or gs://bucket/prefix")
        return value.rstrip("/") if value else value

    def secret_values(self) -> list[str]:
        """Every configured secret, for log redaction."""
        secrets = [self.database_url.get_secret_value()]
        if self.llm_api_key is not None:
            secrets.append(self.llm_api_key.get_secret_value())
        return secrets
