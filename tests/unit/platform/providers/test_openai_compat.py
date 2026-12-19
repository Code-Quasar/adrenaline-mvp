import json
from decimal import Decimal

import httpx
import pytest

from adrenaline.kernel.testing import offline_engine
from adrenaline.platform.providers.errors import (
    InvalidRequestError,
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
    TransientProviderError,
)
from adrenaline.platform.providers.openai_compat.client import ChatClient


def reply(
    content: str, *, thinking: str | None = None, cost: float | None = 0.0003
) -> dict[str, object]:
    message: dict[str, object] = {"role": "assistant", "content": content}
    if thinking:
        message["reasoning"] = thinking
    usage: dict[str, object] = {"prompt_tokens": 90, "completion_tokens": 50}
    if cost is not None:
        usage["cost"] = cost
    return {"choices": [{"message": message, "finish_reason": "stop"}], "usage": usage}


def client(handler: httpx.MockTransport) -> ChatClient:
    return ChatClient(
        base_url="https://llm.test/v1/",
        api_key="k-test",
        timeout_s=5,
        transport=handler,
    )


async def test_sends_model_key_and_json_mode_and_reads_usage() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=reply('{"ok": true}', thinking="hm"))

    answer = await client(httpx.MockTransport(handle)).complete(
        [{"role": "user", "content": "hi"}], model="m-test", json=True, max_tokens=100
    )
    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://llm.test/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer k-test"
    assert body["model"] == "m-test"
    assert body["response_format"] == {"type": "json_object"}
    assert answer.content == '{"ok": true}'
    assert answer.thinking == "hm"
    assert (answer.usage.input_tokens, answer.usage.output_tokens) == (90, 50)
    assert answer.usage.cost_usd == Decimal("0.0003")


async def test_missing_cost_stays_unknown() -> None:
    handler = httpx.MockTransport(lambda _: httpx.Response(200, json=reply("{}", cost=None)))
    answer = await client(handler).complete([{"role": "user", "content": "hi"}], model="m")
    assert answer.usage.cost_usd is None


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, ProviderAuthError),
        (429, RateLimitedError),
        (400, InvalidRequestError),
        (503, ProviderUnavailableError),
        (408, TransientProviderError),
    ],
)
async def test_http_failures_become_provider_errors(status: int, error: type[Exception]) -> None:
    handler = httpx.MockTransport(lambda _: httpx.Response(status, text="nope"))
    with pytest.raises(error):
        await client(handler).complete([{"role": "user", "content": "hi"}], model="m")


async def test_a_timeout_is_safe_to_retry() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(TransientProviderError):
        await client(httpx.MockTransport(handle)).complete(
            [{"role": "user", "content": "hi"}], model="m"
        )


def test_absent_without_settings() -> None:
    assert offline_engine().optional("platform.providers.openai_compat", ChatClient) is None


async def test_built_from_settings() -> None:
    engine = offline_engine(llm_base_url="https://llm.test/v1", llm_api_key="k")
    built = engine.optional("platform.providers.openai_compat", ChatClient)
    assert isinstance(built, ChatClient)
    assert "k" in engine.settings.secret_values()
    await engine.aclose()
