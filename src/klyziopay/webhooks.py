"""Verify the webhooks KlyzioPay sends to your server.

KlyzioPay signs webhooks with the open Standard Webhooks scheme (symmetric ``v1`` signatures):

- headers ``webhook-id``, ``webhook-timestamp`` (Unix seconds) and ``webhook-signature``
  (space-separated ``v1,<base64>`` values; two while a secret is being rotated);
- signed content ``<webhook-id>.<webhook-timestamp>.<raw body>``;
- HMAC-SHA256 with the base64-decoded part of the secret after ``whsec_``;
- a timestamp more than 5 minutes (300 s) from your clock is refused (replay protection).

Sources (checked 2026-12-08): docs/manual/api/webhooks.md (KlyzioPay contract) and
https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md

Always verify the **raw** request body bytes. Parsing and re-serialising the JSON breaks the signature.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
import uuid
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple, Union, cast

from .errors import SignatureVerificationError
from .types import Event

__all__ = ["Webhook", "Webhooks", "DEFAULT_TOLERANCE", "SECRET_PREFIX"]

DEFAULT_TOLERANCE = 300  # seconds
SECRET_PREFIX = "whsec_"

Payload = Union[bytes, bytearray, memoryview, str]
#: A mapping of header name to value (any case), e.g. Flask ``request.headers``, Django
#: ``request.headers`` or ``request.META``, Starlette/FastAPI ``request.headers``, a plain ``dict``,
#: or a list of ``(name, value)`` pairs (ASGI raw headers, ``bytes`` allowed).
Headers = Union[Mapping[str, Any], Iterable[Tuple[Any, Any]]]

_HEADER_ID = "webhook-id"
_HEADER_TIMESTAMP = "webhook-timestamp"
_HEADER_SIGNATURE = "webhook-signature"


def _decode_secret(secret: str) -> bytes:
    if not isinstance(secret, str) or not secret.strip():
        raise ValueError("The webhook secret must be a non-empty string like 'whsec_...'")
    raw = secret.strip()
    if raw.startswith(SECRET_PREFIX):
        raw = raw[len(SECRET_PREFIX) :]
    raw += "=" * (-len(raw) % 4)  # tolerate missing base64 padding
    try:
        key = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("The webhook secret is not valid: expected 'whsec_' followed by base64") from exc
    if not key:
        raise ValueError("The webhook secret is empty after 'whsec_'")
    return key


def _to_bytes(payload: Payload) -> bytes:
    if isinstance(payload, str):
        return payload.encode("utf-8")
    if isinstance(payload, (bytes, bytearray, memoryview)):
        return bytes(payload)
    raise TypeError("payload must be the raw request body as bytes or str")


def _text(value: Any) -> str:
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("latin-1")
    if isinstance(value, (list, tuple)):  # some frameworks give every header as a list of values
        return " ".join(_text(v) for v in value)
    return str(value)


def _normalise_headers(headers: Headers) -> Dict[str, str]:
    """Lower-cased header names. Also understands Django/WSGI ``request.META`` keys (``HTTP_WEBHOOK_ID``)."""
    if headers is None:
        return {}
    items: Iterable[Tuple[Any, Any]]
    if hasattr(headers, "items"):
        items = cast(Mapping[str, Any], headers).items()
    else:
        items = cast(Iterable[Tuple[Any, Any]], headers)
    out: Dict[str, str] = {}
    for name, value in items:
        key = _text(name).strip().lower()
        if key.startswith("http_"):  # WSGI environ / Django META: HTTP_WEBHOOK_ID -> webhook-id
            key = key[5:].replace("_", "-")
        text = _text(value)
        out[key] = f"{out[key]} {text}" if key in out and key == _HEADER_SIGNATURE else text
    return out


class Webhook:
    """Verifies webhooks with one endpoint secret. Needs no API key::

        wh = klyziopay.Webhook(os.environ["KLYZIOPAY_WEBHOOK_SECRET"])
        event = wh.construct_event(raw_body, request.headers)
    """

    def __init__(self, secret: str) -> None:
        self._key = _decode_secret(secret)

    def __repr__(self) -> str:
        return "Webhook(secret='whsec_…')"

    # ------------------------------------------------------------------ signing

    def sign(self, msg_id: str, timestamp: int, payload: Payload) -> str:
        """The ``v1,<base64>`` signature of one message."""
        content = f"{msg_id}.{int(timestamp)}.".encode("utf-8") + _to_bytes(payload)
        digest = hmac.new(self._key, content, hashlib.sha256).digest()
        return "v1," + base64.b64encode(digest).decode("ascii")

    def generate_test_headers(
        self, payload: Payload, msg_id: Optional[str] = None, timestamp: Optional[int] = None
    ) -> Dict[str, str]:
        """Headers exactly like KlyzioPay's, for testing your webhook handler.

        ``msg_id`` defaults to a random ``evt_…`` id and ``timestamp`` to now.
        """
        msg_id = msg_id or f"evt_{uuid.uuid4().hex[:24]}"
        ts = int(time.time()) if timestamp is None else int(timestamp)
        return {
            _HEADER_ID: msg_id,
            _HEADER_TIMESTAMP: str(ts),
            _HEADER_SIGNATURE: self.sign(msg_id, ts, payload),
            "content-type": "application/json",
        }

    # ------------------------------------------------------------------ verifying

    def verify(
        self,
        payload: Payload,
        headers: Headers,
        tolerance: int = DEFAULT_TOLERANCE,
        *,
        now: Optional[float] = None,
    ) -> None:
        """Raises :class:`SignatureVerificationError` unless the webhook is genuine and recent."""
        body = _to_bytes(payload)
        h = _normalise_headers(headers)
        msg_id = h.get(_HEADER_ID, "").strip()
        timestamp = h.get(_HEADER_TIMESTAMP, "").strip()
        signatures = h.get(_HEADER_SIGNATURE, "").strip()
        missing = [
            name
            for name, value in ((_HEADER_ID, msg_id), (_HEADER_TIMESTAMP, timestamp), (_HEADER_SIGNATURE, signatures))
            if not value
        ]
        if missing:
            raise SignatureVerificationError(f"Missing required header(s): {', '.join(missing)}.")
        if not (timestamp.isascii() and timestamp.isdigit()):
            raise SignatureVerificationError("The webhook-timestamp header is not a Unix timestamp in seconds.")
        ts = int(timestamp)
        current = time.time() if now is None else now
        if tolerance is not None and abs(current - ts) > tolerance:
            raise SignatureVerificationError(
                f"The webhook-timestamp is more than {tolerance} seconds from the current time "
                "(an old or replayed message, or a wrong clock)."
            )

        expected = self.sign(msg_id, ts, body).split(",", 1)[1].encode("ascii")
        found_v1 = False
        for entry in signatures.split():
            version, sep, value = entry.partition(",")
            if not sep or version != "v1":
                continue  # other schemes (e.g. v1a / v2a) are not used by KlyzioPay
            found_v1 = True
            if hmac.compare_digest(expected, value.encode("utf-8", "replace")):
                return
        if not found_v1:
            raise SignatureVerificationError("The webhook-signature header has no v1 signature.")
        raise SignatureVerificationError(
            "No signature matches. Check the endpoint secret and that you pass the raw, unmodified body."
        )

    def verify_signature(
        self, payload: Payload, headers: Headers, tolerance: int = DEFAULT_TOLERANCE, *, now: Optional[float] = None
    ) -> bool:
        """``True`` if the webhook is genuine and recent, ``False`` otherwise."""
        try:
            self.verify(payload, headers, tolerance, now=now)
        except SignatureVerificationError:
            return False
        return True

    def construct_event(
        self, payload: Payload, headers: Headers, tolerance: int = DEFAULT_TOLERANCE, *, now: Optional[float] = None
    ) -> Event:
        """Verifies the webhook and returns the parsed :class:`~klyziopay.types.Event`.

        Raises :class:`SignatureVerificationError` if it doesn't verify (answer 400 in that case).
        """
        self.verify(payload, headers, tolerance, now=now)
        try:
            event = json.loads(_to_bytes(payload).decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise SignatureVerificationError("The webhook body is not valid UTF-8 JSON.") from exc
        if not isinstance(event, dict):
            raise SignatureVerificationError("The webhook body is not a JSON object.")
        return cast(Event, event)


class Webhooks:
    """``client.webhooks``: the same checks as :class:`Webhook`, with the secret passed per call."""

    def construct_event(
        self,
        payload: Payload,
        headers: Headers,
        secret: str,
        tolerance: int = DEFAULT_TOLERANCE,
        *,
        now: Optional[float] = None,
    ) -> Event:
        return Webhook(secret).construct_event(payload, headers, tolerance, now=now)

    def verify_signature(
        self,
        payload: Payload,
        headers: Headers,
        secret: str,
        tolerance: int = DEFAULT_TOLERANCE,
        *,
        now: Optional[float] = None,
    ) -> bool:
        return Webhook(secret).verify_signature(payload, headers, tolerance, now=now)

    def generate_test_headers(
        self,
        payload: Payload,
        secret: str,
        msg_id: Optional[str] = None,
        timestamp: Optional[int] = None,
    ) -> Dict[str, str]:
        return Webhook(secret).generate_test_headers(payload, msg_id=msg_id, timestamp=timestamp)

