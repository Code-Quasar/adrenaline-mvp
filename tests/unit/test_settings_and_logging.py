import logging

import pytest
from pydantic import ValidationError

from adrenaline.core.logging import MASK, RedactingFormatter, Redactor
from adrenaline.core.settings import Settings

DB_URL = "postgresql+psycopg://app:s3cret-password@db.internal/adrenaline"


def make_settings(**overrides: object) -> Settings:
    return Settings.model_validate({"database_url": DB_URL, **overrides})


def test_secrets_stay_out_of_repr() -> None:
    settings = make_settings()
    assert "s3cret-password" not in repr(settings)
    assert settings.secret_values() == [DB_URL]


def test_database_url_must_use_psycopg() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+psycopg"):
        make_settings(database_url="postgresql://app@db/adrenaline")


def test_gcp_settings_accept_the_standard_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADRENALINE_DATABASE_URL", DB_URL)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "adrenaline-dev")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/keys/sa.json")
    monkeypatch.setenv("ADRENALINE_GCP_BUCKET", "gs://adrenaline-dev-media/lab/")
    settings = Settings()  # pyright: ignore[reportCallIssue]
    assert settings.gcp_project == "adrenaline-dev"
    assert str(settings.gcp_credentials_file) == "/keys/sa.json"
    assert settings.gcp_bucket == "gs://adrenaline-dev-media/lab"
    assert settings.gcp_location == "global"


def test_gcp_bucket_must_be_a_gs_uri() -> None:
    with pytest.raises(ValidationError, match="gs://"):
        make_settings(gcp_bucket="adrenaline-dev-media")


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
