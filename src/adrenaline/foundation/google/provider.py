"""The Google provider: authenticated clients shared by every Gemini adapter.

Two clients share one API key:

- `client` keeps the SDK's default retries, for reasoning, analysis, status
  polls and downloads, where a repeated request costs little or nothing.
- `billable_client` never retries. The SDK otherwise resends a failed
  `interactions.create` up to four times on 408/409/429/5xx and on connection
  errors. For paid media generation that can start duplicate jobs, so
  retrying those calls is decided by the production executor alone.
"""

from google import genai
from google.genai import types
from google.genai.client import AsyncClient
from pydantic import SecretStr


class GoogleProvider:
    name = "google"

    def __init__(self, api_key: SecretStr, *, timeout_ms: int) -> None:
        key = api_key.get_secret_value()
        self._client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=timeout_ms))
        self._billable = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(
                timeout=timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    @property
    def client(self) -> AsyncClient:
        return self._client.aio

    @property
    def billable_client(self) -> AsyncClient:
        return self._billable.aio

    async def aclose(self) -> None:
        await self._client.aio.aclose()
        await self._billable.aio.aclose()
        self._client.close()
        self._billable.close()

    def __repr__(self) -> str:
        return "GoogleProvider()"
