"""Errors raised by the KlyzioPay SDK.

Every error the API returns uses the standard error envelope::

    {"success": false, "error": {"code", "message", "detail", "fields", "request_id"}}

and is raised as a :class:`KlyzioPayError` subclass chosen by the HTTP status. Branch your logic on
``error.code`` (stable, UPPER_SNAKE_CASE), never on the text.

- ``message`` is user-friendly and safe to show to end users.
- ``detail`` is the technical reason, for logs and developers. Never show it to end users.
- ``fields`` lists field-level validation problems (``[]`` when none).
"""

from __future__ import annotations

from typing import Any, List, Mapping, Optional

__all__ = [
    "KlyzioPayError",
    "InvalidRequestError",
    "AuthenticationError",
    "PermissionDeniedError",
    "NotFoundError",
    "ConflictError",
    "RateLimitError",
    "APIError",
    "APIConnectionError",
    "SignatureVerificationError",
    "error_from_response",
]

#: SDK-only code: the server answered with something that is not a KlyzioPay envelope.
UNEXPECTED_RESPONSE = "UNEXPECTED_RESPONSE"
#: SDK-only code: the server could not be reached (network error or timeout).
CONNECTION_ERROR = "CONNECTION_ERROR"
#: SDK-only code: a webhook failed signature verification.
SIGNATURE_VERIFICATION_FAILED = "SIGNATURE_VERIFICATION_FAILED"


class KlyzioPayError(Exception):
    """Base class of every error raised by the SDK."""

    code: str
    message: str
    detail: Optional[str]
    fields: List[Mapping[str, Any]]
    request_id: Optional[str]
    http_status: Optional[int]

    def __init__(
        self,
        code: str,
        message: str,
        detail: Optional[str] = None,
        fields: Optional[List[Mapping[str, Any]]] = None,
        request_id: Optional[str] = None,
        http_status: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail
        self.fields = list(fields) if fields else []
        self.request_id = request_id
        self.http_status = http_status

    def __str__(self) -> str:
        parts = [f"{self.code}: {self.message}"]
        if self.detail:
            parts.append(f"detail: {self.detail}")
        if self.http_status is not None:
            parts.append(f"http_status: {self.http_status}")
        if self.request_id:
            parts.append(f"request_id: {self.request_id}")
        return " | ".join(parts)

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(code={self.code!r}, message={self.message!r}, "
            f"detail={self.detail!r}, http_status={self.http_status!r}, request_id={self.request_id!r})"
        )


class InvalidRequestError(KlyzioPayError):
    """HTTP 400, e.g. ``VALIDATION_ERROR``. See ``fields`` for the invalid fields."""


class AuthenticationError(KlyzioPayError):
    """HTTP 401 (``UNAUTHORIZED``): missing, malformed, unknown or rolled API key."""


class PermissionDeniedError(KlyzioPayError):
    """HTTP 403, e.g. ``FORBIDDEN``, ``ACCOUNT_NOT_APPROVED``, ``PAYMENTS_NOT_ENABLED``."""


class NotFoundError(KlyzioPayError):
    """HTTP 404 (``NOT_FOUND``)."""


class ConflictError(KlyzioPayError):
    """HTTP 409, e.g. ``CONFLICT``, ``IDEMPOTENCY_CONFLICT``, ``REFUND_NOT_ALLOWED``."""


class RateLimitError(KlyzioPayError):
    """HTTP 429 (``RATE_LIMITED``). Raised after the SDK's own retries are used up."""


class APIError(KlyzioPayError):
    """HTTP 5xx (``INTERNAL_ERROR``, ``PROVIDER_ERROR``, ``PAYMENTS_UNAVAILABLE`` …) or an unexpected answer."""


class APIConnectionError(KlyzioPayError):
    """The API could not be reached (network error or timeout), after the SDK's own retries."""


class SignatureVerificationError(KlyzioPayError):
    """A webhook's signature, timestamp or headers did not verify. Answer the webhook with 400."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            code=SIGNATURE_VERIFICATION_FAILED,
            message="The webhook signature could not be verified.",
            detail=detail,
        )


_BY_STATUS = {
    400: InvalidRequestError,
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    409: ConflictError,
    429: RateLimitError,
}


def _class_for_status(status: int) -> type:
    if status in _BY_STATUS:
        return _BY_STATUS[status]
    if 400 <= status < 500:
        return InvalidRequestError
    return APIError


def error_from_response(status: int, body: Any, request_id_header: Optional[str] = None) -> KlyzioPayError:
    """Builds the right error from an HTTP status and the parsed JSON body (``None`` if not JSON)."""
    cls = _class_for_status(status)
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict) and isinstance(err.get("code"), str):
        fields = err.get("fields")
        detail = err.get("detail")
        return cls(
            code=err["code"],
            message=str(err.get("message") or "Something went wrong. Please try again."),
            detail=detail if isinstance(detail, str) else None,
            fields=fields if isinstance(fields, list) else [],
            request_id=err.get("request_id") if isinstance(err.get("request_id"), str) else request_id_header,
            http_status=status,
        )
    return cls(
        code=UNEXPECTED_RESPONSE,
        message="Something went wrong. Please try again.",
        detail=f"The API answered HTTP {status} without a KlyzioPay error envelope.",
        fields=[],
        request_id=request_id_header,
        http_status=status,
    )
