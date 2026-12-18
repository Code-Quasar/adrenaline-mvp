"""Errors the application raises deliberately, mapped to responses at the edges."""


class AdrenalineError(Exception):
    """Base for expected, user-explainable failures."""


class NotFoundError(AdrenalineError):
    """The resource does not exist, or is not visible to the actor."""


class AccessDeniedError(AdrenalineError):
    """The actor is authenticated but not allowed to act here."""


class ConflictError(AdrenalineError):
    """The request conflicts with current state (duplicate, stale revision)."""
