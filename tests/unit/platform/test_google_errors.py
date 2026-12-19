"""Pins how google-genai failures are classified, against a local stub server.

No real API is called: the provider is aimed at a server on
127.0.0.1 that answers with chosen status codes and counts requests.
"""

import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from adrenaline.platform.providers.errors import (
    InvalidRequestError,
    OutcomeUnknownError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
    RateLimitedError,
    TransientProviderError,
)
from adrenaline.platform.providers.google.errors import translate_google_error
from adrenaline.platform.providers.google.provider import GoogleProvider
from tests.google_stub import stub_provider


@dataclass
class Stub:
    status: int = 500
    requests: int = 0
    headers: dict[str, str] = field(default_factory=dict[str, str])


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> Iterator[Stub]:
    state = Stub()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            state.requests += 1
            body = json.dumps({"error": {"code": state.status, "message": "stubbed"}}).encode()
            self.send_response(state.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for name, value in state.headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    yield state
    server.shutdown()
    server.server_close()


async def billable_failure(provider: GoogleProvider) -> ProviderError:
    with pytest.raises(Exception) as caught:  # noqa: PT011 - classified below
        await provider.billable_client.interactions.create(
            model="gemini-omni-1.2-flash", input="a test clip"
        )
    translated = translate_google_error(caught.value, billable=True)
    assert translated is not None, f"unclassified {type(caught.value).__name__}"
    return translated


def provider() -> GoogleProvider:
    return stub_provider()


async def test_billable_submit_is_sent_exactly_once(stub: Stub) -> None:
    stub.status = 500
    error = await billable_failure(provider())
    assert stub.requests == 1
    assert isinstance(error, OutcomeUnknownError)  # a job may exist; reconcile, never resend


async def test_server_errors_are_retryable_for_non_billable_calls(stub: Stub) -> None:
    stub.status = 500
    with pytest.raises(Exception) as caught:  # noqa: PT011 - classified below
        await provider().billable_client.interactions.create(model="gemini-4-hydrogen", input="x")
    assert isinstance(translate_google_error(caught.value, billable=False), TransientProviderError)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (400, InvalidRequestError),
        (401, ProviderAuthError),
        (403, ProviderAuthError),
        (404, InvalidRequestError),
        (503, ProviderUnavailableError),
        (504, OutcomeUnknownError),
    ],
)
async def test_interactions_status_mapping(
    stub: Stub, status: int, expected: type[ProviderError]
) -> None:
    stub.status = status
    error = await billable_failure(provider())
    assert type(error) is expected
    assert error.status_code == status
    assert error.retryable is expected.retryable


async def test_rate_limit_carries_retry_after(stub: Stub) -> None:
    stub.status, stub.headers = 429, {"Retry-After": "7"}
    error = await billable_failure(provider())
    assert isinstance(error, RateLimitedError)
    assert error.retry_after_s == 7.0


async def test_models_api_errors_are_classified(stub: Stub) -> None:
    stub.status = 400
    with pytest.raises(Exception) as caught:  # noqa: PT011 - the SDK's own type
        await provider().billable_client.models.generate_content(
            model="gemini-4-hydrogen", contents="hi"
        )
    assert isinstance(translate_google_error(caught.value, billable=False), InvalidRequestError)


async def test_no_answer_is_unknown_for_billable_work(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", "http://127.0.0.1:9")  # nothing listens
    with pytest.raises(Exception) as caught:  # noqa: PT011 - classified below
        await provider().billable_client.interactions.create(
            model="gemini-omni-1.2-flash", input="x"
        )
    assert isinstance(translate_google_error(caught.value, billable=True), OutcomeUnknownError)
    assert isinstance(translate_google_error(caught.value, billable=False), TransientProviderError)


def test_unrelated_exceptions_are_not_provider_errors() -> None:
    assert translate_google_error(ValueError("x"), billable=True) is None


def test_provider_repr_hides_credentials() -> None:
    assert "test-token" not in repr(stub_provider("http://127.0.0.1:9"))
