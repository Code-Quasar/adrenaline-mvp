"""Translation of google-genai exceptions into Adrenaline's provider errors.

The Interactions API raises the exception classes of
`google.genai._interactions`; the older Models API raises
`google.genai.errors`. Both are handled here and nowhere else. The mapping is
pinned by `tests/unit/foundation/test_google_errors.py` against a local stub
server, so an SDK upgrade that changes it fails loudly.
"""

from collections.abc import Mapping
from typing import cast

import httpx
from google.genai import _interactions as interactions_sdk  # pyright: ignore[reportPrivateUsage]
from google.genai import errors as genai_errors

from adrenaline.platform.providers.errors import (
    InvalidRequestError,
    OutcomeUnknownError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
    RateLimitedError,
    TransientProviderError,
)

PROVIDER = "google"

# Server failures after which a job may still have been created upstream.
# 502/503 mean the request was refused before processing, so they are not here.
_MAYBE_ACCEPTED = frozenset({500, 504})


def translate_google_error(error: BaseException, *, billable: bool) -> ProviderError | None:
    """Classify a google-genai failure; `None` when it is not a provider error.

    `billable` marks requests that start paid work (media generation). For
    those, any failure that leaves acceptance in doubt is `OutcomeUnknownError`
    rather than retryable.
    """
    match error:
        case interactions_sdk.APITimeoutError() | interactions_sdk.APIConnectionError():
            return _no_answer(error, billable)
        case interactions_sdk.APIStatusError():
            response = error.response
            return _from_status(
                response.status_code, str(error), _retry_after(response.headers), billable
            )
        case genai_errors.APIError():
            # The SDK types `response` as a union of transport response classes.
            headers = _headers_of(error.response)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
            return _from_status(error.code, str(error), _retry_after(headers), billable)
        case httpx.TimeoutException() | httpx.TransportError():
            return _no_answer(error, billable)
        case _:
            return None


def _no_answer(error: BaseException, billable: bool) -> ProviderError:
    message = f"no response from provider: {type(error).__name__}"
    if billable:
        return OutcomeUnknownError(message, provider=PROVIDER)
    return TransientProviderError(message, provider=PROVIDER)


def _from_status(
    status: int, message: str, retry_after_s: float | None, billable: bool
) -> ProviderError:
    error_class: type[ProviderError]
    if status == 429:
        error_class = RateLimitedError
    elif status in (401, 403):
        error_class = ProviderAuthError
    elif status in _MAYBE_ACCEPTED:
        error_class = OutcomeUnknownError if billable else TransientProviderError
    elif status in (502, 503):
        error_class = ProviderUnavailableError
    elif status >= 500 or status in (408, 409):
        error_class = TransientProviderError
    else:
        error_class = InvalidRequestError
    return error_class(
        message,
        provider=PROVIDER,
        status_code=status,
        retry_after_s=retry_after_s if error_class.retryable else None,
    )


def _headers_of(response: object) -> Mapping[str, str] | None:
    headers: object = getattr(response, "headers", None)
    return cast(Mapping[str, str], headers) if isinstance(headers, Mapping) else None


def _retry_after(headers: Mapping[str, str] | None) -> float | None:
    value = headers.get("retry-after") if headers is not None else None
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None  # HTTP-date form; callers fall back to their own backoff
