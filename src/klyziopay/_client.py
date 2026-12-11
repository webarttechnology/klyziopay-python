"""The ``KlyzioPay`` client."""

from __future__ import annotations

import random
import re
import time
from typing import Callable, Literal, Optional, cast
from urllib.parse import urlsplit

from ._requestor import Requestor
from ._resources import Events, Payments, Refunds, WebhookDeliveries, WebhookEndpoints
from ._transport import Transport, urllib_transport
from .webhooks import Webhooks

_API_KEY = re.compile(r"^kp_(test|live)_sk_[A-Za-z0-9]+$")


class KlyzioPay:
    """A client for the KlyzioPay API. Use it from your server only: the secret key must stay secret.

    ::

        client = klyziopay.KlyzioPay(os.environ["KLYZIOPAY_SECRET_KEY"], base_url="http://localhost:4000")
        payment = client.payments.create(amount=49900, currency="INR", return_url="https://shop.example/thanks")

    :param api_key: a secret API key, ``kp_test_sk_…`` (test mode) or ``kp_live_sk_…`` (live mode).
    :param base_url: the API's origin, e.g. ``http://localhost:4000``. Required. The SDK adds ``/v1``.
    :param timeout: seconds to wait for each HTTP attempt (default 30).
    :param max_retries: extra attempts after a network error, timeout, 429, 502, 503 or 504 (default 2).
    :param transport: advanced: replace the HTTP layer (see ``klyziopay._transport.Transport``).
    :param sleep: advanced: replace ``time.sleep`` between retries (for tests).
    """

    payments: Payments
    refunds: Refunds
    webhook_endpoints: WebhookEndpoints
    webhook_deliveries: WebhookDeliveries
    events: Events
    webhooks: Webhooks

    def __init__(
        self,
        api_key: str,
        *,
        base_url: Optional[str] = None,
        timeout: float = 30,
        max_retries: int = 2,
        transport: Optional[Transport] = None,
        sleep: Optional[Callable[[float], None]] = None,
    ) -> None:
        if not isinstance(api_key, str) or not api_key:
            raise ValueError("api_key is required: a secret key like 'kp_test_sk_...' or 'kp_live_sk_...'")
        match = _API_KEY.match(api_key)
        if not match:
            raise ValueError(
                "api_key is not a KlyzioPay secret key. Expected 'kp_test_sk_...' or 'kp_live_sk_...' "
                "(create one in the dashboard under Developers)."
            )
        self._mode = cast(Literal["test", "live"], match.group(1))

        if not base_url or not isinstance(base_url, str):
            raise ValueError(
                "base_url is required, e.g. KlyzioPay(api_key, base_url='http://localhost:4000'). "
                "Use the API address your KlyzioPay account was given."
            )
        parts = urlsplit(base_url.strip())
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("base_url must be an http(s) URL such as 'https://api.example.com'")
        if parts.query or parts.fragment:
            raise ValueError("base_url must not contain a query string or fragment")
        path = parts.path.rstrip("/")
        if not path.endswith("/v1"):
            path += "/v1"
        self._base_url = f"{parts.scheme}://{parts.netloc}{path}"

        if not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be a positive number of seconds")
        if not isinstance(max_retries, int) or isinstance(max_retries, bool) or max_retries < 0:
            raise ValueError("max_retries must be an integer >= 0")

        self._requestor = Requestor(
            api_key=api_key,
            api_base=self._base_url,
            timeout=float(timeout),
            max_retries=max_retries,
            transport=transport or urllib_transport,
            sleep=sleep or time.sleep,
            rand=random.random,
        )
        self.payments = Payments(self._requestor)
        self.refunds = Refunds(self._requestor)
        self.webhook_endpoints = WebhookEndpoints(self._requestor)
        self.webhook_deliveries = WebhookDeliveries(self._requestor)
        self.events = Events(self._requestor)
        self.webhooks = Webhooks()

    @property
    def mode(self) -> Literal["test", "live"]:
        """``"test"`` or ``"live"``, from the API key."""
        return self._mode

    @property
    def base_url(self) -> str:
        """The API base the SDK calls, ending in ``/v1``."""
        return self._base_url

    def __repr__(self) -> str:  # never print the key
        return f"KlyzioPay(mode={self._mode!r}, base_url={self._base_url!r})"
