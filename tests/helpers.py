"""Test helpers: a scripted fake transport (no network) and envelope builders."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping, Optional, Union
from urllib.parse import parse_qs, urlsplit

import klyziopay
from klyziopay import HttpResponse

API_KEY = "kp_test_sk_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6"
BASE = "http://localhost:4000"


def ok(data: Any, status: int = 200, pagination: Optional[Dict[str, Any]] = None) -> HttpResponse:
    meta: Dict[str, Any] = {"request_id": "req_test"}
    if pagination is not None:
        meta["pagination"] = pagination
    return HttpResponse(status, {"Content-Type": "application/json"}, json.dumps({"success": True, "data": data, "meta": meta}).encode())


def err(
    status: int,
    code: str,
    message: str = "msg",
    detail: Optional[str] = "detail",
    fields: Optional[List[Dict[str, str]]] = None,
    headers: Optional[Dict[str, str]] = None,
) -> HttpResponse:
    body = {
        "success": False,
        "error": {
            "code": code,
            "message": message,
            "detail": detail,
            "fields": fields if fields is not None else [],
            "request_id": "req_err",
        },
    }
    return HttpResponse(status, headers or {}, json.dumps(body).encode())


class Call:
    def __init__(self, method: str, url: str, headers: Mapping[str, str], body: Optional[bytes], timeout: float):
        self.method = method
        self.url = url
        self.headers = dict(headers)
        self.body = body
        self.timeout = timeout

    @property
    def path(self) -> str:
        return urlsplit(self.url).path

    @property
    def query(self) -> Dict[str, List[str]]:
        return parse_qs(urlsplit(self.url).query)

    @property
    def json(self) -> Any:
        return None if self.body is None else json.loads(self.body.decode())


class FakeTransport:
    """Returns (or raises) the scripted items in order and records every call."""

    def __init__(self, *responses: Union[HttpResponse, BaseException]) -> None:
        self.responses = list(responses)
        self.calls: List[Call] = []

    def __call__(self, method: str, url: str, headers: Mapping[str, str], body: Optional[bytes], timeout: float) -> HttpResponse:
        self.calls.append(Call(method, url, headers, body, timeout))
        if not self.responses:
            raise AssertionError(f"unexpected extra request {method} {url}")
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def make_client(*responses: Union[HttpResponse, BaseException], **kwargs: Any):
    transport = FakeTransport(*responses)
    sleeps: List[float] = []
    client = klyziopay.KlyzioPay(
        kwargs.pop("api_key", API_KEY),
        base_url=kwargs.pop("base_url", BASE),
        transport=transport,
        sleep=sleeps.append,
        **kwargs,
    )
    return client, transport, sleeps


PAYMENT = {
    "id": "pay_7Hn3vBc9WdKq2xLm4RtA",
    "mode": "test",
    "amount": 49900,
    "currency": "INR",
    "status": "pending",
    "failure_code": None,
    "amount_refunded": 0,
    "description": None,
    "reference": "order_1042",
    "customer": None,
    "method": None,
    "checkout_url": "https://pay.example/checkout/x",
    "return_url": "https://your-site.example/thanks",
    "mandate_id": None,
    "created_at": "2026-11-17T10:00:00.000Z",
    "updated_at": "2026-11-17T10:00:01.000Z",
}

REFUND = {
    "id": "rf_Qm4xT2bLp9WcNs7KdE1a",
    "payment_id": "pay_7Hn3vBc9WdKq2xLm4RtA",
    "mode": "test",
    "amount": 20000,
    "currency": "INR",
    "status": "succeeded",
    "reason": "One item returned",
    "created_at": "2026-11-17T11:00:00.000Z",
    "updated_at": "2026-11-17T11:00:01.000Z",
}

ENDPOINT = {
    "id": "we_7Hn2Kp4Lq9Rs1Tv3Wx5Y",
    "mode": "test",
    "url": "https://your-site.example/webhooks/klyziopay",
    "description": "Order service",
    "enabled_events": ["payment.succeeded"],
    "status": "enabled",
    "disabled_reason": None,
    "secret_rotation_expires_at": None,
    "created_at": "2026-12-08T10:00:00.000Z",
    "updated_at": "2026-12-08T10:00:00.000Z",
}

DELIVERY = {
    "id": "whd_AAAAAAAAAAAAAAAAAAAA",
    "endpoint_id": "we_7Hn2Kp4Lq9Rs1Tv3Wx5Y",
    "event_id": "evt_8sKq2LmN4pR7tV1xZ3bC5dF6",
    "event_type": "webhook_endpoint.test",
    "status": "pending",
    "attempts": 0,
    "next_attempt_at": "2026-12-08T10:00:00.000Z",
    "last_attempt_at": None,
    "last_response_status": None,
    "last_error": None,
    "created_at": "2026-12-08T10:00:00.000Z",
    "updated_at": "2026-12-08T10:00:00.000Z",
}
