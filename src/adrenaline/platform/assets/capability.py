"""Where media bytes live.

`MediaStore` is the port; `LocalMediaStore` keeps files on disk for
development and tests. An object-storage implementation replaces it in
deployment without touching callers.
"""

import asyncio
import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from adrenaline.core import trace
from adrenaline.kernel.factory import Kernel

_KEY = re.compile(r"^[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)*$")
_CHUNK = 1024 * 1024


class InvalidKeyError(ValueError):
    pass


class MissingObjectError(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class StoredObject:
    key: str
    size: int
    sha256: str


def validate_key(key: str) -> str:
    """Keys are lowercase relative paths with no empty, dot or dot-dot segments."""
    if (
        len(key) > 512
        or not _KEY.fullmatch(key)
        or any(part in {".", ".."} for part in key.split("/"))
    ):
        raise InvalidKeyError(f"invalid media key {key!r}")
    return key


class MediaStore(Protocol):
    async def put_file(self, key: str, source: Path) -> StoredObject: ...
    async def put_bytes(self, key: str, data: bytes) -> StoredObject: ...
    async def read_bytes(self, key: str) -> bytes: ...
    async def exists(self, key: str) -> bool: ...
    async def delete(self, key: str) -> None: ...


class LocalMediaStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    async def put_file(self, key: str, source: Path) -> StoredObject:
        with trace.step("store", "save file", key=key) as out:
            stored = await asyncio.to_thread(self._put_file, validate_key(key), source)
            out.update(path=self._root / key, bytes=stored.size, sha256=stored.sha256)
        return stored

    async def put_bytes(self, key: str, data: bytes) -> StoredObject:
        with trace.step("store", "save bytes", key=key) as out:
            stored = await asyncio.to_thread(self._put_bytes, validate_key(key), data)
            out.update(path=self._root / key, bytes=stored.size, sha256=stored.sha256)
        return stored

    async def read_bytes(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError:
            raise MissingObjectError(key) from None

    async def exists(self, key: str) -> bool:
        return await asyncio.to_thread(self._path(key).is_file)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._path(key).unlink, missing_ok=True)

    def path(self, key: str) -> Path:
        """Where a stored object is on disk, for tools that read files (ffmpeg, compilers)."""
        return self._path(key)

    def _path(self, key: str) -> Path:
        return self._root / validate_key(key)

    def _put_file(self, key: str, source: Path) -> StoredObject:
        digest, size = hashlib.sha256(), 0
        with source.open("rb") as reader, self._atomic_writer(key) as writer:
            while chunk := reader.read(_CHUNK):
                digest.update(chunk)
                size += len(chunk)
                writer.write(chunk)
        return StoredObject(key=key, size=size, sha256=digest.hexdigest())

    def _put_bytes(self, key: str, data: bytes) -> StoredObject:
        with self._atomic_writer(key) as writer:
            writer.write(data)
        return StoredObject(key=key, size=len(data), sha256=hashlib.sha256(data).hexdigest())

    def _atomic_writer(self, key: str) -> _AtomicWriter:
        return _AtomicWriter(self._root / key)


class _AtomicWriter:
    """Write to a temporary file, then rename: readers never see partial media."""

    def __init__(self, target: Path) -> None:
        self._target = target

    def __enter__(self) -> _AtomicWriter:
        self._target.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=self._target.parent, prefix=".partial-")
        self._file = os.fdopen(handle, "wb")
        self._temp = Path(name)
        return self

    def write(self, data: bytes) -> None:
        self._file.write(data)

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self._file.close()
        if exc_type is None:
            os.replace(self._temp, self._target)
        else:
            self._temp.unlink(missing_ok=True)


def build(kernel: Kernel) -> LocalMediaStore:
    return LocalMediaStore(kernel.settings.media_root)
