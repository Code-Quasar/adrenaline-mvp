"""Provider failures, classified by what the caller may safely do next.

Adapters translate every provider SDK exception into one of these, so the
production executor decides retries from the class, never from a provider's
status codes or exception types.
"""

from typing import ClassVar


class ProviderError(Exception):
    retryable: ClassVar[bool] = False

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        status_code: int | None = None,
        retry_after_s: float | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.retry_after_s = retry_after_s


class TransientProviderError(ProviderError):
    """Failed before any work was accepted; safe to retry with backoff."""

    retryable = True


class RateLimitedError(ProviderError):
    """Quota or rate limit; retry after `retry_after_s` when given."""

    retryable = True


class ProviderUnavailableError(ProviderError):
    """The provider is down or overloaded; retry within a bounded budget."""

    retryable = True


class InvalidRequestError(ProviderError):
    """The request is wrong (a compiler bug or a violated model limit). Never retry."""


class ProviderAuthError(ProviderError):
    """Credentials or permissions are wrong. A configuration problem; never retry."""


class ContentBlockedError(ProviderError):
    """The provider refused the content. No blind retry; the request must change."""


class OutcomeUnknownError(ProviderError):
    """A billable request may have been accepted, but no answer arrived.

    Resubmitting could pay twice. The caller must reconcile (look the job up)
    or escalate; it must never resubmit automatically.
    """
