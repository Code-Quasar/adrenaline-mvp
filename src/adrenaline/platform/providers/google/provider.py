"""The Google provider: Gemini platform clients in our own GCP project.

Models are called through the Gemini platform (`enterprise=True`), billed to
the project's Cloud Billing account, with Google Cloud credentials rather
than an AI Studio API key. Two clients share those credentials:

- `client` keeps the SDK's default retries, for reasoning, analysis and
  status polls, where a repeated request costs little or nothing.
- `billable_client` never retries. The SDK otherwise resends a failed
  `interactions.create` up to four times on 408/409/429/5xx and on connection
  errors. For paid media generation that can start duplicate jobs, so
  retrying those calls is decided by the production executor alone.
"""

from pathlib import Path
from typing import cast

import google.auth
from google import genai
from google.auth.credentials import Credentials
from google.genai import types
from google.genai.client import AsyncClient
from google.oauth2 import service_account

from adrenaline.platform.providers.google.storage import CloudStorage

_SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


def load_credentials(credentials_file: Path | None) -> Credentials:
    """A service-account file when given, otherwise Application Default Credentials."""
    if credentials_file is not None:
        return service_account.Credentials.from_service_account_file(  # pyright: ignore[reportUnknownMemberType]
            str(credentials_file), scopes=_SCOPES
        )
    found = google.auth.default(scopes=_SCOPES)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    return cast(Credentials, found[0])


class GoogleProvider:
    name = "google"

    def __init__(
        self,
        *,
        project: str,
        location: str,
        bucket: str,
        credentials: Credentials,
        timeout_ms: int,
        base_url: str | None = None,
        storage_endpoint: str | None = None,
    ) -> None:
        def client(retry: types.HttpRetryOptions | None, at: str = location) -> genai.Client:
            return genai.Client(
                enterprise=True,
                project=project,
                location=at,
                credentials=credentials,
                http_options=types.HttpOptions(
                    timeout=timeout_ms, base_url=base_url, retry_options=retry
                ),
            )

        self._make = client
        self._location = location
        self._regional: dict[str, genai.Client] = {}
        self._client = client(None)
        self._billable = client(types.HttpRetryOptions(attempts=1))
        self.storage = CloudStorage(
            bucket, project=project, credentials=credentials, endpoint=storage_endpoint
        )

    @property
    def client(self) -> AsyncClient:
        return self._client.aio

    def client_at(self, location: str | None) -> AsyncClient:
        """The retrying client, in another location than the provider's own.

        Models are served per location, and a location's shared capacity can be
        full while another's is not.
        """
        if location is None or location == self._location:
            return self.client
        if location not in self._regional:
            self._regional[location] = self._make(None, location)
        return self._regional[location].aio

    @property
    def billable_client(self) -> AsyncClient:
        return self._billable.aio

    async def aclose(self) -> None:
        await self._client.aio.aclose()
        for regional in self._regional.values():
            await regional.aio.aclose()
        await self._billable.aio.aclose()
        self._client.close()
        self._billable.close()
        self.storage.close()

    def __repr__(self) -> str:
        return "GoogleProvider()"
