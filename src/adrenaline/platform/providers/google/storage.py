"""Cloud Storage exchange area for Gemini platform models.

On the Gemini platform there is no Files API: input images are read from
`gs://` URIs and generated videos are written under a `gs://` prefix. This
bucket is only a hand-off point with Google; Adrenaline's own media store
keeps the durable copy.
"""

# google-cloud-storage has incomplete type annotations; this module is the
# typed boundary around it, so unknown-type checks are relaxed here only.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false

import asyncio
from pathlib import Path

from google.auth.credentials import Credentials
from google.cloud import storage  # pyright: ignore[reportMissingTypeStubs]

from adrenaline.core import trace
from adrenaline.platform.providers.errors import TransientProviderError


def split_gs_uri(uri: str) -> tuple[str, str]:
    """`gs://bucket/a/b` -> (`bucket`, `a/b`)."""
    if not uri.startswith("gs://"):
        raise ValueError(f"not a gs:// URI: {uri}")
    bucket, _, name = uri.removeprefix("gs://").partition("/")
    if not bucket:
        raise ValueError(f"no bucket in {uri}")
    return bucket, name


class CloudStorage:
    def __init__(
        self,
        base_uri: str,
        *,
        project: str,
        credentials: Credentials,
        endpoint: str | None = None,
    ) -> None:
        self._bucket_name, prefix = split_gs_uri(base_uri.rstrip("/"))
        self._prefix = f"{prefix}/" if prefix else ""
        options = {"api_endpoint": endpoint} if endpoint else None
        self._client = storage.Client(
            project=project, credentials=credentials, client_options=options
        )

    def uri(self, path: str) -> str:
        return f"gs://{self._bucket_name}/{self._prefix}{path}"

    async def put_input(self, path: Path, *, sha256: str, mime_type: str) -> str:
        """Upload an input once per content; returns its gs:// URI."""
        name = f"{self._prefix}inputs/{sha256}{path.suffix.lower()}"
        blob = self._client.bucket(self._bucket_name).blob(name)

        def upload() -> bool:
            if blob.exists():
                return False  # same content already there
            blob.upload_from_filename(str(path), content_type=mime_type)
            return True

        uri = f"gs://{self._bucket_name}/{name}"
        with trace.step("storage", "upload input", uri=uri, mime_type=mime_type) as out:
            try:
                out["uploaded"] = await asyncio.to_thread(upload)
            except Exception as error:
                raise TransientProviderError(
                    f"upload failed: {error}", provider="google"
                ) from error
        return uri

    async def read(self, uri: str) -> bytes:
        bucket, name = split_gs_uri(uri)
        blob = self._client.bucket(bucket).blob(name)
        with trace.step("storage", "download", uri=uri) as out:
            try:
                data: bytes = await asyncio.to_thread(blob.download_as_bytes)
            except Exception as error:
                raise TransientProviderError(
                    f"download failed: {error}", provider="google"
                ) from error
            if not data:
                raise TransientProviderError("empty download", provider="google")
            out["bytes"] = len(data)
        return data

    async def list(self, path: str) -> list[str]:
        """gs:// URIs of the objects under `path` (relative to the exchange prefix)."""
        prefix = f"{self._prefix}{path}"

        def names() -> list[str]:
            blobs = self._client.list_blobs(self._bucket_name, prefix=prefix)
            return [str(blob.name) for blob in blobs]

        with trace.step("storage", "list", prefix=self.uri(path)) as out:
            try:
                found = await asyncio.to_thread(names)
            except Exception as error:
                raise TransientProviderError(
                    f"listing failed: {error}", provider="google"
                ) from error
            out["objects"] = len(found)
        return [f"gs://{self._bucket_name}/{name}" for name in found]

    def close(self) -> None:
        self._client.close()
