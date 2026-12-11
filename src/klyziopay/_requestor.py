"""Sends API requests: auth, idempotency keys, JSON, retries with backoff, and error mapping."""

from __future__ import annotations

import email.utils
import http.client
import json
import platform
import random
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Mapping, Optional
from urllib.parse import quote, urlencode

from ._transport import HttpResponse, Transport
from ._version import __version__
from .errors import (
    CONNECTION_ERROR,
    UNEXPECTED_RESPONSE,
    APIConnectionError,
    APIError,
    KlyzioPayError,
    error_from_response,
)

USER_AGENT = f"klyziopay-python/{__version__} python/{platform.python_version()}"

#: HTTP statuses retried by the SDK (with the same Idempotency-Key).
RETRY_STATUSES = frozenset({429, 502, 503, 504})
#: Error codes never retried, even on a retryable status: retrying can't change the answer.
#: - PAYMENTS_UNAVAILABLE / WEBHOOKS_UNAVAILABLE: a server setting, not a passing problem.
NON_RETRYABLE_CODES = frozenset({"PAYMENTS_UNAVAILABLE", "WEBHOOKS_UNAVAILABLE"})
#: On a POST/PATCH, a PROVIDER_ERROR is stored under the Idempotency-Key, so a retry with the same key
#: returns the same result. The API docs say to retry later with a NEW key.
NON_RETRYABLE_CODES_FOR_WRITES = frozenset({"PROVIDER_ERROR"})

INITIAL_RETRY_DELAY = 0.5  # seconds
MAX_RETRY_DELAY = 8.0  # seconds, for our own backoff
MAX_RETRY_AFTER = 60.0  # seconds; a longer Retry-After is not waited for (the error is raised)

_WRITE_METHODS = frozenset({"POST", "PATCH"})


def new_idempotency_key() -> str:
    """``sdk_`` + a random UUID4 (40 characters; the API allows 8–100 letters, digits, ``-`` and ``_``)."""
    return f"sdk_{uuid.uuid4()}"


def path_segment(value: str, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{what} must be a non-empty string")
    return quote(value, safe="")


def _header(headers: Mapping[str, str], name: str) -> Optional[str]:
    lname = name.lower()
    for key, value in headers.items():
        if key.lower() == lname:
            return value
    return None


def parse_retry_after(value: Optional[str], now: Optional[float] = None) -> Optional[float]:
    """Seconds from a ``Retry-After`` header (delta-seconds or HTTP-date), or ``None``."""
    if value is None:
        return None
    value = value.strip()
    try:
        seconds = float(value)
        return seconds if seconds >= 0 else None
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    current = now if now is not None else time.time()
    return max(0.0, when.timestamp() - current)


class Requestor:
    def __init__(
        self,
        api_key: str,
        api_base: str,
        timeout: float,
        max_retries: int,
        transport: Transport,
        sleep: Callable[[float], None],
        rand: Callable[[], float],
    ) -> None:
        self._api_key = api_key
        self._api_base = api_base
        self.timeout = timeout
        self.max_retries = max_retries
        self._transport = transport
        self._sleep = sleep
        self._rand = rand

    # ------------------------------------------------------------------ backoff

    def retry_delay(self, retry_number: int, retry_after: Optional[float]) -> float:
        """Delay before retry ``retry_number`` (1-based): exponential with jitter, or Retry-After."""
        if retry_after is not None:
            return min(retry_after, MAX_RETRY_AFTER)
        base = min(MAX_RETRY_DELAY, INITIAL_RETRY_DELAY * (2 ** (retry_number - 1)))
        # "Equal jitter": between half and the full delay, so clients that failed together spread out.
        return base * (0.5 + 0.5 * self._rand())

    # ------------------------------------------------------------------ request

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Mapping[str, Any]] = None,
        body: Any = None,
        has_body: bool = False,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Sends one API call and returns the parsed success envelope (``{"success", "data", "meta"}``)."""
        method = method.upper()
        url = self._api_base + path
        if params:
            query = {k: _query_value(v) for k, v in params.items() if v is not None}
            if query:
                url += "?" + urlencode(query)

        headers: Dict[str, str] = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        data: Optional[bytes] = None
        if has_body:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if method in _WRITE_METHODS:
            # One key for the whole call, reused by every retry below, so a retry can't do the work twice.
            headers["Idempotency-Key"] = idempotency_key or new_idempotency_key()

        retries_done = 0
        while True:
            try:
                response = self._transport(method, url, headers, data, self.timeout)
            except (OSError, http.client.HTTPException) as exc:
                if retries_done < self.max_retries:
                    retries_done += 1
                    self._sleep(self.retry_delay(retries_done, None))
                    continue
                raise APIConnectionError(
                    code=CONNECTION_ERROR,
                    message="We couldn't reach KlyzioPay. Please check your connection and try again.",
                    detail=f"Request {method} {path} failed after {retries_done + 1} attempt(s): "
                    f"{type(exc).__name__}: {exc}",
                    fields=[],
                    request_id=None,
                    http_status=None,
                ) from exc

            if 200 <= response.status < 300:
                return self._parse_success(response)

            error = self._parse_error(response)
            if retries_done < self.max_retries and self._should_retry(method, response.status, error):
                retries_done += 1
                retry_after = parse_retry_after(_header(response.headers, "Retry-After"))
                if retry_after is not None and retry_after > MAX_RETRY_AFTER:
                    raise error  # the server asks for a long pause: let the caller decide
                self._sleep(self.retry_delay(retries_done, retry_after))
                continue
            raise error

    @staticmethod
    def _should_retry(method: str, status: int, error: KlyzioPayError) -> bool:
        if status not in RETRY_STATUSES:
            return False
        if error.code in NON_RETRYABLE_CODES:
            return False
        if method in _WRITE_METHODS and error.code in NON_RETRYABLE_CODES_FOR_WRITES:
            return False
        return True

    @staticmethod
    def _parse_success(response: HttpResponse) -> Dict[str, Any]:
        try:
            envelope = json.loads(response.body.decode("utf-8")) if response.body else None
        except (UnicodeDecodeError, ValueError):
            envelope = None
        if not isinstance(envelope, dict) or envelope.get("success") is not True:
            raise APIError(
                code=UNEXPECTED_RESPONSE,
                message="Something went wrong. Please try again.",
                detail=f"The API answered HTTP {response.status} without a KlyzioPay success envelope.",
                fields=[],
                request_id=_header(response.headers, "X-Request-Id"),
                http_status=response.status,
            )
        return envelope

    @staticmethod
    def _parse_error(response: HttpResponse) -> KlyzioPayError:
        try:
            body = json.loads(response.body.decode("utf-8")) if response.body else None
        except (UnicodeDecodeError, ValueError):
            body = None
        return error_from_response(response.status, body, _header(response.headers, "X-Request-Id"))


def _query_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return format_datetime(value)
    return str(value)


def format_datetime(value: datetime) -> str:
    """ISO 8601 in UTC with a ``Z``. Naive datetimes are refused: their time zone is unknown."""
    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        raise ValueError("datetime values must be timezone-aware, e.g. datetime.now(timezone.utc)")
    utc = value.astimezone(timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"
