import hashlib
from pathlib import Path

import pytest

from adrenaline.platform.assets.capability import (
    InvalidKeyError,
    LocalMediaStore,
    MissingObjectError,
)


@pytest.fixture
def store(tmp_path: Path) -> LocalMediaStore:
    return LocalMediaStore(tmp_path / "media")


async def test_round_trip(store: LocalMediaStore) -> None:
    stored = await store.put_bytes("ws/1/clip.mp4", b"video-bytes")
    assert stored.size == 11
    assert stored.sha256 == hashlib.sha256(b"video-bytes").hexdigest()
    assert await store.exists("ws/1/clip.mp4")
    assert await store.read_bytes("ws/1/clip.mp4") == b"video-bytes"
    await store.delete("ws/1/clip.mp4")
    assert not await store.exists("ws/1/clip.mp4")


async def test_put_file_streams_and_hashes(store: LocalMediaStore, tmp_path: Path) -> None:
    source = tmp_path / "upload.bin"
    source.write_bytes(b"x" * (3 * 1024 * 1024 + 5))
    stored = await store.put_file("ws/1/upload.bin", source)
    assert stored.size == source.stat().st_size
    assert stored.sha256 == hashlib.sha256(source.read_bytes()).hexdigest()


async def test_no_partial_files_remain(store: LocalMediaStore, tmp_path: Path) -> None:
    await store.put_bytes("ws/a.txt", b"a")
    assert [p.name for p in (tmp_path / "media" / "ws").iterdir()] == ["a.txt"]


@pytest.mark.parametrize("key", ["../escape", "/absolute", "a//b", "a/./b", "Upper/case", "", "a/"])
async def test_unsafe_keys_are_refused(store: LocalMediaStore, key: str) -> None:
    with pytest.raises(InvalidKeyError):
        await store.put_bytes(key, b"x")


async def test_missing_object(store: LocalMediaStore) -> None:
    with pytest.raises(MissingObjectError):
        await store.read_bytes("ws/missing.mp4")
