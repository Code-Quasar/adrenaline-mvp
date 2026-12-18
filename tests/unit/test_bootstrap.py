from pathlib import Path

from adrenaline.bootstrap import build_engine_room
from adrenaline.core.settings import Settings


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
    room = build_engine_room(settings(repo_root, tmp_path), configure_logs=False)
    assert room.google is None
    assert len(room.models) == 4
    assert room.skills.version
    await room.aclose()


async def test_builds_the_google_provider_when_configured(repo_root: Path, tmp_path: Path) -> None:
    room = build_engine_room(
        settings(repo_root, tmp_path, gemini_api_key="test-key-not-real"), configure_logs=False
    )
    assert room.google is not None
    await room.aclose()
