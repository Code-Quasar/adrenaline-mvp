"""Capabilities are built by their own factories, in dependency order."""

from pathlib import Path

import pytest
from google.oauth2.credentials import Credentials

from adrenaline.bootstrap import build_engine
from adrenaline.core.settings import Settings
from adrenaline.kernel.factory import CapabilityUnavailableError
from adrenaline.kernel.registry import RegistryError
from adrenaline.make.image.capability import ImageStep
from adrenaline.platform.catalog.capability import ModelCatalog
from adrenaline.platform.providers.google import provider
from adrenaline.platform.providers.google.provider import GoogleProvider
from adrenaline.platform.skills.capability import SkillLibrary
from adrenaline.studio.api.console import Console


def settings(repo_root: Path, tmp_path: Path, **extra: object) -> Settings:
    return Settings.model_validate(
        {
            "database_url": "postgresql+psycopg://app:pw@127.0.0.1:1/never-connected",
            "skills_root": repo_root / "skills",
            "media_root": tmp_path / "media",
            **extra,
        }
    )


async def test_builds_without_provider_credentials(repo_root: Path, tmp_path: Path) -> None:
    engine = build_engine(settings(repo_root, tmp_path), configure_logs=False)
    assert engine.optional("platform.providers.google", GoogleProvider) is None
    assert not engine.get("make.image", ImageStep).live  # plans, never sends
    assert len(engine.get("platform.catalog", ModelCatalog)) == 5
    assert engine.get("platform.skills", SkillLibrary).version
    assert isinstance(engine.get("studio.api", Console), Console)
    with pytest.raises(CapabilityUnavailableError):
        engine.get("platform.providers.google", GoogleProvider)
    await engine.aclose()


async def test_builds_the_google_provider_when_configured(
    repo_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Path | None] = []

    def fake_credentials(path: Path | None) -> Credentials:
        seen.append(path)
        return Credentials(token="test-token-not-real")  # pyright: ignore[reportUnknownMemberType]

    monkeypatch.setattr(provider, "load_credentials", fake_credentials)
    config = settings(
        repo_root,
        tmp_path,
        gcp_project="adrenaline-dev",
        gcp_bucket="gs://adrenaline-dev-media/lab",
        gcp_credentials_file="/keys/sa.json",
    )
    engine = build_engine(config, configure_logs=False)
    google = engine.get("platform.providers.google", GoogleProvider)
    assert google.storage.uri("x") == "gs://adrenaline-dev-media/lab/x"
    image = engine.get("make.image", ImageStep)
    assert image.live
    assert image is engine.get("make.image", ImageStep)
    assert seen == [Path("/keys/sa.json")]
    await engine.aclose()


async def test_refuses_what_it_cannot_build(repo_root: Path, tmp_path: Path) -> None:
    engine = build_engine(settings(repo_root, tmp_path), configure_logs=False)
    with pytest.raises(RegistryError, match="no node"):
        engine.get("decide.nothing", object)
    with pytest.raises(RegistryError, match="no build"):
        engine.get("platform.media", object)
    with pytest.raises(RegistryError, match="not an implemented capability"):
        engine.get("plan", object)
    with pytest.raises(TypeError):
        engine.get("platform.catalog", SkillLibrary)
    await engine.aclose()
