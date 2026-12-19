"""A chat-completions client for any OpenAI-compatible endpoint.

Plain httpx instead of a vendor SDK: the surface we need is one POST. Every
failure leaves as a provider-neutral `ProviderError`, so callers decide
retries from its class.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, cast

import httpx

from adrenaline.platform.providers.errors import (
    InvalidRequestError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
    RateLimitedError,
    TransientProviderError,
)

PROVIDER = "openai_compat"


@dataclass(frozen=True, slots=True)
class ChatUsage:
    input_tokens: int
    output_tokens: int
    # Some endpoints (Featherless) report what the call cost; None when they do not.
    cost_usd: Decimal | None


@dataclass(frozen=True, slots=True)
class ChatReply:
    content: str
    # The model's visible thinking, when the endpoint returns it apart from the answer.
    thinking: str | None
    finish_reason: str | None
    usage: ChatUsage


class ChatClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout_s: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_s,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        json: bool = False,
        max_tokens: int = 8192,
        temperature: float | None = None,
    ) -> ChatReply:
        body: dict[str, Any] = {"model": model, "messages": messages, "max_tokens": max_tokens}
        if json:
            body["response_format"] = {"type": "json_object"}
        if temperature is not None:
            body["temperature"] = temperature
        try:
            response = await self._http.post("/chat/completions", json=body)
        except httpx.TimeoutException as error:
            # Reasoning calls are cheap and side-effect free, so a timeout is safe to retry.
            raise TransientProviderError(f"timed out: {error}", provider=PROVIDER) from error
        except httpx.TransportError as error:
            raise TransientProviderError(
                f"connection failed: {error}", provider=PROVIDER
            ) from error
        if response.status_code >= 400:
            raise _error(response)
        return _reply(response.json())


def _reply(data: Any) -> ChatReply:
    try:
        choice = cast(dict[str, Any], data["choices"][0])
        message = cast(dict[str, Any], choice["message"])
        usage = cast(dict[str, Any], data.get("usage") or {})
    except (KeyError, IndexError, TypeError) as error:
        raise ProviderError(f"unexpected reply shape: {error}", provider=PROVIDER) from error
    cost = usage.get("cost")
    thinking = message.get("reasoning") or message.get("reasoning_content")
    return ChatReply(
        content=str(message.get("content") or ""),
        thinking=str(thinking) if thinking else None,
        finish_reason=choice.get("finish_reason"),
        usage=ChatUsage(
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            cost_usd=Decimal(str(cost)) if cost is not None else None,
        ),
    )


def _error(response: httpx.Response) -> ProviderError:
    status = response.status_code
    message = f"{status}: {response.text[:300]}"
    match status:
        case 401 | 403:
            return ProviderAuthError(message, provider=PROVIDER, status_code=status)
        case 429:
            after = response.headers.get("retry-after")
            retry = float(after) if after and after.replace(".", "", 1).isdigit() else None
            return RateLimitedError(
                message, provider=PROVIDER, status_code=status, retry_after_s=retry
            )
        case 408:
            return TransientProviderError(message, provider=PROVIDER, status_code=status)
        case _ if status >= 500:
            return ProviderUnavailableError(message, provider=PROVIDER, status_code=status)
        case _:
            return InvalidRequestError(message, provider=PROVIDER, status_code=status)
