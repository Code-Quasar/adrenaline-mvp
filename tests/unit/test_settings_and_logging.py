import logging

import pytest
from pydantic import SecretStr, ValidationError

from adrenaline.core.logging import MASK, RedactingFormatter, Redactor
from adrenaline.core.settings import Settings

DB_URL = "postgresql+psycopg://app:s3cret-password@db.internal/adrenaline"


def make_settings(**overrides: object) -> Settings:
    return Settings.model_validate({"database_url": DB_URL, **overrides})


def test_secrets_stay_out_of_repr() -> None:
    settings = make_settings(gemini_api_key="AIzaFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKE123")
    assert "s3cret-password" not in repr(settings)
    assert "AIzaFAKE" not in repr(settings)
    assert settings.secret_values() == [DB_URL, "AIzaFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKE123"]


def test_database_url_must_use_psycopg() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+psycopg"):
        make_settings(database_url="postgresql://app@db/adrenaline")


def test_gemini_key_accepts_the_standard_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADRENALINE_DATABASE_URL", DB_URL)
    monkeypatch.setenv("GEMINI_API_KEY", "standard-variable-key")
    settings = Settings()  # pyright: ignore[reportCallIssue]
    assert settings.gemini_api_key == SecretStr("standard-variable-key")


def test_redactor_masks_configured_secrets_and_credential_shapes() -> None:
    redact = Redactor(["configured-secret-value", "short"])
    text = (
        "key=configured-secret-value url=postgresql+psycopg://u:pw@h/db "
        "Authorization: Bearer abc.def-ghi x-goog-api-key: plainkey123 "
        "google=AIza" + "B" * 35 + " short stays"
    )
    redacted = redact(text)
    assert "configured-secret-value" not in redacted
    assert "u:pw@" not in redacted
    assert f"u:{MASK}@" in redacted
    assert "abc.def-ghi" not in redacted
    assert "plainkey123" not in redacted
    assert "AIzaB" not in redacted
    assert "short stays" in redacted  # too short to be treated as a secret


def test_formatter_masks_secrets_inside_tracebacks() -> None:
    formatter = RedactingFormatter(Redactor(["leaked-token-123"]))
    try:
        raise RuntimeError("request failed with leaked-token-123")
    except RuntimeError:
        record = logging.LogRecord("t", logging.ERROR, __file__, 1, "boom", None, None)
        import sys

        record.exc_info = sys.exc_info()
    assert "leaked-token-123" not in formatter.format(record)
