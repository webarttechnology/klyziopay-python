"""KlyzioPay server SDK for Python.

::

    import klyziopay

    client = klyziopay.KlyzioPay("kp_test_sk_...", base_url="http://localhost:4000")
    payment = client.payments.create(amount=49900, currency="INR", return_url="https://shop.example/thanks")
"""

from . import types
from ._client import KlyzioPay
from ._resources import NOT_GIVEN
from ._transport import HttpResponse, Transport
from ._version import __version__
from .errors import (
    APIConnectionError,
    APIError,
    AuthenticationError,
    ConflictError,
    InvalidRequestError,
    KlyzioPayError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    SignatureVerificationError,
)
from .pagination import ListPage
from .webhooks import Webhook

__all__ = [
    "__version__",
    "KlyzioPay",
    "Webhook",
    "ListPage",
    "HttpResponse",
    "Transport",
    "NOT_GIVEN",
    "types",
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
]
