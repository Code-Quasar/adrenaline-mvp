"""Process configuration, read from the environment (or a local `.env`).

Secrets are `SecretStr`, so they never appear in `repr`, logs or tracebacks
unless code explicitly calls `get_secret_value()`. Only the composition root
and provider construction should do that.
"""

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
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    database_url: SecretStr = Field(
        description=f"SQLAlchemy URL; must start with {_DATABASE_SCHEME}",
    )
    gemini_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ADRENALINE_GEMINI_API_KEY", "GEMINI_API_KEY"),
    )
    model_request_timeout_ms: int = Field(default=120_000, gt=0)

    media_root: Path = Path("var/media")
    skills_root: Path = Path("skills")

    @field_validator("database_url")
    @classmethod
    def _require_psycopg_url(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith(_DATABASE_SCHEME):
            raise ValueError(f"database_url must start with {_DATABASE_SCHEME}")
        return value

    def secret_values(self) -> list[str]:
        """Every configured secret, for log redaction."""
        secrets = [self.database_url, self.gemini_api_key]
        return [s.get_secret_value() for s in secrets if s is not None]
