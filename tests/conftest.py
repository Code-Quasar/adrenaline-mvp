from pathlib import Path

import pytest

from adrenaline.core.settings import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never see a developer's .env or real credentials, so nothing can bill."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in (
        "ADRENALINE_DATABASE_URL",
        "ADRENALINE_GCP_PROJECT",
        "ADRENALINE_GCP_BUCKET",
        "ADRENALINE_GCP_CREDENTIALS_FILE",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_APPLICATION_CREDENTIALS",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT
