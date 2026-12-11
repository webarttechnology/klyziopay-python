"""API resources: ``client.payments``, ``client.refunds``, ``client.webhook_endpoints`` …

Every method takes keyword arguments and returns the API's ``data`` as plain dicts (typed with the
``TypedDict``\\s in :mod:`klyziopay.types`). List methods return a :class:`~klyziopay.pagination.ListPage`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional, Union, cast

from ._requestor import Requestor, format_datetime, path_segment
from .pagination import ListPage, page_from_envelope
from .types import (
    DeletedWebhookEndpoint,
    Event,
    Payment,
    PaymentCustomerParams,
    Refund,
    WebhookDelivery,
    WebhookEndpoint,
)


class _NotGiven:
    """Marks an argument that was not passed (different from ``None``, which means "clear it")."""

    _instance: Optional["_NotGiven"] = None

    def __new__(cls) -> "_NotGiven":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "NOT_GIVEN"

    def __bool__(self) -> bool:
        return False


NOT_GIVEN: Any = _NotGiven()


class _Resource:
    def __init__(self, requestor: Requestor) -> None:
        self._requestor = requestor

    def _data(self, envelope: Dict[str, Any]) -> Any:
        return envelope.get("data")

    def _list(self, path: str, params: Dict[str, Any]) -> ListPage[Any]:
        def fetch(cursor: Optional[str]) -> ListPage[Any]:
            query = dict(params)
            if cursor is not None:
                query["cursor"] = cursor
            envelope = self._requestor.request("GET", path, params=query)
            return page_from_envelope(envelope, fetch_next=fetch)

        return fetch(params.pop("cursor", None))


class Payments(_Resource):
    """``/v1/payments``: take a payment on KlyzioPay's hosted payment page."""

    def create(
        self,
        *,
        amount: int,
        currency: str,
        return_url: str,
        description: Optional[str] = None,
        reference: Optional[str] = None,
        customer: Optional[PaymentCustomerParams] = None,
        idempotency_key: Optional[str] = None,
    ) -> Payment:
        """Creates a payment. Send the customer's browser to the returned ``checkout_url``.

        ``amount`` is in minor units (``49900`` = 499.00). ``customer`` is ``None`` or a dict with
        ``name`` / ``email`` / ``phone`` (never ``{}``).
        """
        body: Dict[str, Any] = {
            "amount": amount,
            "currency": currency,
            "return_url": return_url,
            "description": description,
            "reference": reference,
            "customer": customer,
        }
        envelope = self._requestor.request(
            "POST", "/payments", body=body, has_body=True, idempotency_key=idempotency_key
        )
        return cast(Payment, self._data(envelope))

    def retrieve(self, id: str) -> Payment:
        """The payment's current state. Use it to confirm a payment before you ship an order."""
        envelope = self._requestor.request("GET", f"/payments/{path_segment(id, 'id')}")
        return cast(Payment, self._data(envelope))

    def list(
        self,
        *,
        status: Optional[str] = None,
        q: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        refund: Optional[str] = None,
    ) -> ListPage[Payment]:
        """Payments in the key's mode, newest first. ``limit`` is 1–100 (default 25).

        ``refund``: ``any`` (payments with a refund), ``in_progress`` (a refund isn't complete yet), or ``partial`` /
        ``full`` (complete refunds).
        """
        return self._list(
            "/payments", {"status": status, "refund": refund, "q": q, "limit": limit, "cursor": cursor}
        )

    def refund(
        self,
        payment_id: str,
        *,
        amount: Optional[int] = None,
        reason: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> Refund:
        """Refunds all (``amount=None``) or part of a succeeded payment. Check the refund's ``status``."""
        body = {"amount": amount, "reason": reason}
        envelope = self._requestor.request(
            "POST",
            f"/payments/{path_segment(payment_id, 'payment_id')}/refunds",
            body=body,
            has_body=True,
            idempotency_key=idempotency_key,
        )
        return cast(Refund, self._data(envelope))


class Refunds(_Resource):
    """``/v1/refunds``: read refunds. Create one with ``client.payments.refund(...)``."""

    def retrieve(self, id: str) -> Refund:
        envelope = self._requestor.request("GET", f"/refunds/{path_segment(id, 'id')}")
        return cast(Refund, self._data(envelope))

    def list(
        self,
        *,
        status: Optional[str] = None,
        payment_id: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> ListPage[Refund]:
        return self._list(
            "/refunds", {"status": status, "payment_id": payment_id, "limit": limit, "cursor": cursor}
        )


class WebhookEndpoints(_Resource):
    """``/v1/webhook_endpoints``: where KlyzioPay sends signed events."""

    def create(
        self,
        *,
        url: str,
        enabled_events: List[str],
        description: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> WebhookEndpoint:
        """Creates an endpoint. The response's ``secret`` is shown only here (and on rotate): store it."""
        body = {"url": url, "enabled_events": list(enabled_events), "description": description}
        envelope = self._requestor.request(
            "POST", "/webhook_endpoints", body=body, has_body=True, idempotency_key=idempotency_key
        )
        return cast(WebhookEndpoint, self._data(envelope))

    def retrieve(self, id: str) -> WebhookEndpoint:
        envelope = self._requestor.request("GET", f"/webhook_endpoints/{path_segment(id, 'id')}")
        return cast(WebhookEndpoint, self._data(envelope))

    def list(self) -> ListPage[WebhookEndpoint]:
        """All endpoints in the key's mode (at most 16), newest first. ``has_more`` is always ``False``."""
        return self._list("/webhook_endpoints", {})

    def update(
        self,
        id: str,
        *,
        url: str = NOT_GIVEN,
        enabled_events: List[str] = NOT_GIVEN,
        description: Optional[str] = NOT_GIVEN,
        status: Literal["enabled", "disabled"] = NOT_GIVEN,
        idempotency_key: Optional[str] = None,
    ) -> WebhookEndpoint:
        """Changes only the fields you pass. ``description=None`` clears the description."""
        body: Dict[str, Any] = {}
        if url is not NOT_GIVEN:
            body["url"] = url
        if enabled_events is not NOT_GIVEN:
            body["enabled_events"] = list(enabled_events)
        if description is not NOT_GIVEN:
            body["description"] = description
        if status is not NOT_GIVEN:
            body["status"] = status
        if not body:
            raise ValueError("update() needs at least one of url, enabled_events, description, status")
        envelope = self._requestor.request(
            "PATCH",
            f"/webhook_endpoints/{path_segment(id, 'id')}",
            body=body,
            has_body=True,
            idempotency_key=idempotency_key,
        )
        return cast(WebhookEndpoint, self._data(envelope))

    def delete(self, id: str) -> DeletedWebhookEndpoint:
        """Deletes the endpoint. Returns ``{"id": "we_…", "deleted": True}``."""
        envelope = self._requestor.request("DELETE", f"/webhook_endpoints/{path_segment(id, 'id')}")
        return cast(DeletedWebhookEndpoint, self._data(envelope))

    def rotate_secret(
        self,
        id: str,
        *,
        expire_previous_in_hours: Optional[int] = None,
        idempotency_key: Optional[str] = None,
    ) -> WebhookEndpoint:
        """Issues a new ``secret``. The old one keeps signing for ``expire_previous_in_hours`` (0–72, default 24)."""
        has_body = expire_previous_in_hours is not None
        envelope = self._requestor.request(
            "POST",
            f"/webhook_endpoints/{path_segment(id, 'id')}/rotate_secret",
            body={"expire_previous_in_hours": expire_previous_in_hours} if has_body else None,
            has_body=has_body,
            idempotency_key=idempotency_key,
        )
        return cast(WebhookEndpoint, self._data(envelope))

    def send_test(self, id: str, *, idempotency_key: Optional[str] = None) -> WebhookDelivery:
        """Queues a ``webhook_endpoint.test`` event to this endpoint. Returns the (pending) delivery."""
        envelope = self._requestor.request(
            "POST", f"/webhook_endpoints/{path_segment(id, 'id')}/test", idempotency_key=idempotency_key
        )
        return cast(WebhookDelivery, self._data(envelope))

    def list_deliveries(
        self,
        id: str,
        *,
        status: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> ListPage[WebhookDelivery]:
        """The endpoint's deliveries, newest first (kept for 30 days)."""
        return self._list(
            f"/webhook_endpoints/{path_segment(id, 'id')}/deliveries",
            {"status": status, "limit": limit, "cursor": cursor},
        )


class WebhookDeliveries(_Resource):
    """``/v1/webhook_deliveries``."""

    def retry(self, id: str, *, idempotency_key: Optional[str] = None) -> WebhookDelivery:
        """Sends a ``failed`` or ``pending`` delivery again now."""
        envelope = self._requestor.request(
            "POST", f"/webhook_deliveries/{path_segment(id, 'id')}/retry", idempotency_key=idempotency_key
        )
        return cast(WebhookDelivery, self._data(envelope))


class Events(_Resource):
    """``/v1/events``: every event, kept for 30 days. Use it to catch up after downtime."""

    def retrieve(self, id: str) -> Event:
        envelope = self._requestor.request("GET", f"/events/{path_segment(id, 'id')}")
        return cast(Event, self._data(envelope))

    def list(
        self,
        *,
        type: Optional[str] = None,
        created_after: Union[str, datetime, None] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> ListPage[Event]:
        """Events, newest first. ``type`` is one type or a prefix like ``"payment.*"``.

        ``created_after`` is an ISO 8601 string or a timezone-aware ``datetime``.
        """
        if isinstance(created_after, datetime):
            created_after = format_datetime(created_after)
        return self._list(
            "/events", {"type": type, "created_after": created_after, "limit": limit, "cursor": cursor}
        )

