"""Freesound APIv2: text search and preview downloads, with a token.

Only sounds an ad may use are ever returned: Creative Commons 0 (no
conditions) and Attribution (credit the author). Non-commercial and
Sampling+ sounds are filtered out by the search and checked again here,
because an ad is commercial use.
"""

from dataclasses import dataclass
from typing import Any

import httpx

from adrenaline.platform.providers.errors import (
    InvalidRequestError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
    RateLimitedError,
    TransientProviderError,
)

PROVIDER = "freesound"
BASE_URL = "https://freesound.org/apiv2"
SEARCH = "/search/"
_FIELDS = "id,name,username,license,duration,previews,url"
_LICENCES = '("Creative Commons 0" OR "Attribution")'
# Licence URLs an ad may use: public domain (CC0) and plain Attribution, any version.
_USABLE = ("creativecommons.org/publicdomain/zero/", "creativecommons.org/licenses/by/")


@dataclass(frozen=True, slots=True)
class Sound:
    id: int
    name: str
    username: str
    licence_url: str
    duration_s: float
    preview_url: str
    page_url: str

    @property
    def public_domain(self) -> bool:
        return "publicdomain/zero" in self.licence_url

    @property
    def credit(self) -> str:
        licence = "CC0" if self.public_domain else "CC BY"
        return f'"{self.name}" by {self.username} ({self.page_url}), {licence}'


def usable(licence_url: str) -> bool:
    return any(part in licence_url for part in _USABLE)


class FreesoundClient:
    def __init__(
        self,
        *,
        api_key: str,
        timeout_s: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"Authorization": f"Token {api_key}"},
            timeout=timeout_s,
            transport=transport,
            follow_redirects=True,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def search(self, query: str, *, max_s: float, count: int = 10) -> list[Sound]:
        """Sounds for `query` no longer than `max_s`, most relevant first, ads-safe only."""
        params = {
            "query": query,
            "filter": f"duration:[0.2 TO {max_s:.1f}] license:{_LICENCES}",
            "fields": _FIELDS,
            "page_size": str(count),
        }
        body = await self._get_json(SEARCH, params)
        sounds = [_sound(item) for item in body.get("results", [])]
        return [s for s in sounds if s is not None and usable(s.licence_url)]

    async def preview(self, sound: Sound) -> bytes:
        try:
            response = await self._http.get(sound.preview_url)
        except httpx.TransportError as error:
            raise TransientProviderError(str(error), provider=PROVIDER) from error
        if response.status_code != 200:
            raise _error(response)
        return response.content

    async def _get_json(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        try:
            response = await self._http.get(path, params=params)
        except httpx.TimeoutException as error:
            raise TransientProviderError(f"timed out: {error}", provider=PROVIDER) from error
        except httpx.TransportError as error:
            raise TransientProviderError(str(error), provider=PROVIDER) from error
        if response.status_code != 200:
            raise _error(response)
        body: dict[str, Any] = response.json()
        return body


def _sound(item: dict[str, Any]) -> Sound | None:
    previews: dict[str, str] = item.get("previews") or {}
    preview = previews.get("preview-hq-mp3") or previews.get("preview-lq-mp3")
    if preview is None:
        return None
    return Sound(
        id=int(item["id"]),
        name=str(item.get("name", "")),
        username=str(item.get("username", "")),
        licence_url=str(item.get("license", "")),
        duration_s=float(item.get("duration") or 0),
        preview_url=preview,
        page_url=str(item.get("url", f"https://freesound.org/s/{item['id']}/")),
    )


def _error(response: httpx.Response) -> ProviderError:
    status = response.status_code
    message = f"{status}: {response.text[:300]}"
    match status:
        case 401 | 403:
            return ProviderAuthError(message, provider=PROVIDER, status_code=status)
        case 429:
            return RateLimitedError(message, provider=PROVIDER, status_code=status)
        case _ if status >= 500:
            return ProviderUnavailableError(message, provider=PROVIDER, status_code=status)
        case _:
            return InvalidRequestError(message, provider=PROVIDER, status_code=status)
