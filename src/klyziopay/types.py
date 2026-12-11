"""Types of the objects the KlyzioPay API returns, for type checkers.

At runtime every object is a plain ``dict`` parsed from JSON. Empty values follow the API's rules:
an object with nothing in it is ``None`` (never ``{}``), and a list with nothing in it is ``[]``
(never ``None``). New fields may be added to any object in a minor release, so don't fail on keys
you don't know.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, NotRequired, Optional, TypedDict, Union

__all__ = [
    "Mode",
    "Currency",
    "PaymentStatus",
    "PaymentFailureCode",
    "PaymentMethodType",
    "RefundStatus",
    "WebhookEndpointStatus",
    "WebhookEndpointDisabledReason",
    "WebhookDeliveryStatus",
    "EventType",
    "PaymentCustomer",
    "PaymentCustomerParams",
    "PaymentMethod",
    "Payment",
    "Refund",
    "WebhookEndpoint",
    "DeletedWebhookEndpoint",
    "WebhookDelivery",
    "TestEventObject",
    "EventData",
    "Event",
    "FieldError",
]

Mode = Literal["test", "live"]
Currency = Literal["INR", "USD", "EUR", "GBP"]
PaymentStatus = Literal["created", "pending", "succeeded", "failed", "cancelled"]
PaymentFailureCode = Literal[
    "card_declined",
    "risk_declined",
    "authentication_timeout",
    "invalid_request",
    "processing_error",
    "configuration_error",
    "customer_cancelled",
    "abandoned",
]
PaymentMethodType = Literal["card", "upi", "netbanking", "pay_later", "other"]
RefundStatus = Literal["pending", "succeeded", "failed"]
WebhookEndpointStatus = Literal["enabled", "disabled"]
WebhookEndpointDisabledReason = Literal["manual", "gone"]
WebhookDeliveryStatus = Literal["pending", "succeeded", "failed"]
EventType = Literal[
    "payment.created",
    "payment.pending",
    "payment.succeeded",
    "payment.failed",
    "payment.cancelled",
    "refund.created",
    "refund.succeeded",
    "refund.failed",
    "webhook_endpoint.test",
]


class PaymentCustomer(TypedDict):
    name: Optional[str]
    email: Optional[str]
    #: Digits only, without the country code.
    phone: Optional[str]


class PaymentCustomerParams(TypedDict, total=False):
    """``customer`` for ``payments.create``. Every key is optional; pass ``None`` instead of ``{}``."""

    name: Optional[str]
    email: Optional[str]
    phone: Optional[str]


class PaymentMethod(TypedDict):
    type: PaymentMethodType
    card_brand: Optional[str]
    card_type: Optional[str]
    country: Optional[str]


class Payment(TypedDict):
    id: str
    mode: Mode
    #: Minor units, e.g. 49900 = 499.00.
    amount: int
    currency: str
    status: PaymentStatus
    failure_code: Optional[PaymentFailureCode]
    amount_refunded: int
    #: The part of ``amount_refunded`` still in progress at the payment network (minor units). ``0`` once every
    #: refund is complete. Older API versions don't send it.
    amount_refund_pending: NotRequired[int]
    description: Optional[str]
    reference: Optional[str]
    customer: Optional[PaymentCustomer]
    method: Optional[PaymentMethod]
    #: The payment page. ``None`` once the payment is final.
    checkout_url: Optional[str]
    return_url: str
    #: The recurring payment this payment set up or charged. ``None`` otherwise.
    mandate_id: NotRequired[Optional[str]]
    created_at: str
    updated_at: str


class Refund(TypedDict):
    id: str
    payment_id: str
    mode: Mode
    amount: int
    currency: str
    status: RefundStatus
    reason: Optional[str]
    #: When the refund was adjusted: your balance didn't cover it, so it was paid to the customer first and taken
    #: from your next payment. ``None`` = not adjusted. Older API versions don't send it.
    adjusted_at: NotRequired[Optional[str]]
    created_at: str
    updated_at: str


class WebhookEndpoint(TypedDict):
    id: str
    mode: Mode
    url: str
    description: Optional[str]
    #: Event types, or ``["*"]`` for all. Never empty.
    enabled_events: List[str]
    status: WebhookEndpointStatus
    disabled_reason: Optional[WebhookEndpointDisabledReason]
    secret_rotation_expires_at: Optional[str]
    #: ``url`` (KlyzioPay sends to ``url``) or ``cli`` (the ``klyziopay listen`` endpoint, test mode).
    kind: NotRequired[str]
    #: ``cli`` endpoints: when the CLI last asked for events. ``None`` for ``url`` endpoints.
    last_seen_at: NotRequired[Optional[str]]
    created_at: str
    updated_at: str
    #: ``whsec_…``. Only in the create and rotate_secret responses. Store it safely.
    secret: NotRequired[str]


class DeletedWebhookEndpoint(TypedDict):
    id: str
    deleted: bool


class WebhookDelivery(TypedDict):
    id: str
    endpoint_id: str
    event_id: str
    event_type: str
    status: WebhookDeliveryStatus
    attempts: int
    next_attempt_at: Optional[str]
    last_attempt_at: Optional[str]
    last_response_status: Optional[int]
    #: e.g. ``timeout``, ``connection_failed``, ``http_500``. ``None`` if it succeeded.
    last_error: Optional[str]
    #: First 2 KB of your server's last answer. ``None`` before the first answer.
    last_response_body: NotRequired[Optional[str]]
    #: How long the last attempt took, in milliseconds.
    last_response_ms: NotRequired[Optional[int]]
    created_at: str
    updated_at: str


class TestEventObject(TypedDict):
    message: str


class EventData(TypedDict):
    #: The payment or refund as it was at the moment of the event (or a test message).
    object: Union[Payment, Refund, TestEventObject, Dict[str, Any]]


class Event(TypedDict):
    id: str
    #: An :data:`EventType`. New types may be added, so treat unknown ones as "ignore".
    type: str
    mode: Mode
    created_at: str
    data: EventData


class FieldError(TypedDict):
    field: str
    issue: str
