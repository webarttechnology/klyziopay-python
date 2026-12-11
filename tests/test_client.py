from __future__ import annotations

import http.client
import socket
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone

import klyziopay
from klyziopay import HttpResponse
from klyziopay._requestor import parse_retry_after
from tests.helpers import API_KEY, DELIVERY, ENDPOINT, PAYMENT, REFUND, err, make_client, ok


class ClientConfigTests(unittest.TestCase):
    def test_mode_from_key(self) -> None:
        client, _, _ = make_client()
        self.assertEqual(client.mode, "test")
        live, _, _ = make_client(api_key="kp_live_sk_" + "x" * 32)
        self.assertEqual(live.mode, "live")

    def test_rejects_bad_keys(self) -> None:
        for key in ["", "sk_test_123", "kp_test_pk_abc", "kp_prod_sk_abc", "kp_test_sk_", "kp_test_sk_a-b"]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                klyziopay.KlyzioPay(key, base_url="http://localhost:4000")

    def test_base_url_required(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            klyziopay.KlyzioPay(API_KEY)
        self.assertIn("base_url is required", str(ctx.exception))
        for bad in ["localhost:4000", "ftp://x.example", "https://x.example/?a=1"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                klyziopay.KlyzioPay(API_KEY, base_url=bad)

    def test_base_url_normalised(self) -> None:
        for given in ["http://localhost:4000", "http://localhost:4000/", "http://localhost:4000/v1", "http://localhost:4000/v1/"]:
            with self.subTest(given=given):
                self.assertEqual(klyziopay.KlyzioPay(API_KEY, base_url=given).base_url, "http://localhost:4000/v1")
        self.assertEqual(
            klyziopay.KlyzioPay(API_KEY, base_url="https://gw.example/pay").base_url, "https://gw.example/pay/v1"
        )

    def test_repr_hides_key(self) -> None:
        client, _, _ = make_client()
        self.assertNotIn(API_KEY, repr(client))
        self.assertNotIn("sk_", repr(client))

    def test_bad_timeout_and_retries(self) -> None:
        with self.assertRaises(ValueError):
            klyziopay.KlyzioPay(API_KEY, base_url="http://x.example", timeout=0)
        with self.assertRaises(ValueError):
            klyziopay.KlyzioPay(API_KEY, base_url="http://x.example", max_retries=-1)


class RequestBuildingTests(unittest.TestCase):
    def test_create_payment(self) -> None:
        client, t, _ = make_client(ok(PAYMENT, 201), timeout=12)
        result = client.payments.create(
            amount=49900,
            currency="INR",
            return_url="https://your-site.example/thanks",
            reference="order_1042",
            customer={"name": "Ananya Iyer", "email": "ananya@example.com", "phone": None},
        )
        self.assertEqual(result, PAYMENT)
        call = t.calls[0]
        self.assertEqual(call.method, "POST")
        self.assertEqual(call.url, "http://localhost:4000/v1/payments")
        self.assertEqual(call.timeout, 12.0)
        self.assertEqual(call.headers["Authorization"], f"Bearer {API_KEY}")
        self.assertEqual(call.headers["Content-Type"], "application/json")
        self.assertEqual(call.headers["Accept"], "application/json")
        self.assertRegex(call.headers["User-Agent"], r"^klyziopay-python/0\.1\.0 python/\d+\.\d+\.\d+")
        self.assertRegex(call.headers["Idempotency-Key"], r"^sdk_[0-9a-f-]{36}$")
        self.assertEqual(
            call.json,
            {
                "amount": 49900,
                "currency": "INR",
                "return_url": "https://your-site.example/thanks",
                "description": None,
                "reference": "order_1042",
                "customer": {"name": "Ananya Iyer", "email": "ananya@example.com", "phone": None},
            },
        )

    def test_own_idempotency_key_is_used(self) -> None:
        client, t, _ = make_client(ok(PAYMENT, 201))
        client.payments.create(amount=100, currency="INR", return_url="https://x.example", idempotency_key="order_1042_1")
        self.assertEqual(t.calls[0].headers["Idempotency-Key"], "order_1042_1")

    def test_each_call_gets_a_new_key(self) -> None:
        client, t, _ = make_client(ok(PAYMENT, 201), ok(PAYMENT, 201))
        client.payments.create(amount=100, currency="INR", return_url="https://x.example")
        client.payments.create(amount=100, currency="INR", return_url="https://x.example")
        self.assertNotEqual(t.calls[0].headers["Idempotency-Key"], t.calls[1].headers["Idempotency-Key"])

    def test_get_has_no_body_and_no_idempotency_key(self) -> None:
        client, t, _ = make_client(ok(PAYMENT))
        client.payments.retrieve("pay_7Hn3vBc9WdKq2xLm4RtA")
        call = t.calls[0]
        self.assertEqual((call.method, call.path), ("GET", "/v1/payments/pay_7Hn3vBc9WdKq2xLm4RtA"))
        self.assertIsNone(call.body)
        self.assertNotIn("Idempotency-Key", call.headers)
        self.assertNotIn("Content-Type", call.headers)

    def test_ids_are_path_escaped(self) -> None:
        client, t, _ = make_client(ok(PAYMENT))
        client.payments.retrieve("pay_../x?y")
        self.assertEqual(t.calls[0].url, "http://localhost:4000/v1/payments/pay_..%2Fx%3Fy")
        with self.assertRaises(ValueError):
            client.payments.retrieve("")

    def test_refund_full_and_partial(self) -> None:
        client, t, _ = make_client(ok(REFUND, 201), ok(REFUND, 201))
        client.payments.refund("pay_7Hn3vBc9WdKq2xLm4RtA")
        client.payments.refund("pay_7Hn3vBc9WdKq2xLm4RtA", amount=20000, reason="One item returned", idempotency_key="rf_1042_1")
        self.assertEqual(t.calls[0].path, "/v1/payments/pay_7Hn3vBc9WdKq2xLm4RtA/refunds")
        self.assertEqual(t.calls[0].json, {"amount": None, "reason": None})  # never {}
        self.assertEqual(t.calls[1].json, {"amount": 20000, "reason": "One item returned"})
        self.assertEqual(t.calls[1].headers["Idempotency-Key"], "rf_1042_1")

    def test_list_query_drops_none(self) -> None:
        client, t, _ = make_client(ok([], pagination={"has_more": False, "next_cursor": None}))
        page = client.payments.list(status="succeeded", limit=10)
        self.assertEqual(t.calls[0].path, "/v1/payments")
        self.assertEqual(t.calls[0].query, {"status": ["succeeded"], "limit": ["10"]})
        self.assertEqual(page.data, [])
        self.assertFalse(page.has_more)
        self.assertIsNone(page.next_cursor)

    def test_list_payments_refund_filter(self) -> None:
        client, t, _ = make_client(*[ok([], pagination={"has_more": False, "next_cursor": None})] * 4)
        for value in ("any", "in_progress", "partial", "full"):
            client.payments.list(refund=value)
        self.assertEqual([c.path for c in t.calls], ["/v1/payments"] * 4)
        self.assertEqual(
            [c.query for c in t.calls],
            [{"refund": ["any"]}, {"refund": ["in_progress"]}, {"refund": ["partial"]}, {"refund": ["full"]}],
        )

    def test_refunds_resource(self) -> None:
        client, t, _ = make_client(ok(REFUND), ok([REFUND], pagination={"has_more": False, "next_cursor": None}))
        self.assertEqual(client.refunds.retrieve("rf_Qm4xT2bLp9WcNs7KdE1a")["id"], "rf_Qm4xT2bLp9WcNs7KdE1a")
        client.refunds.list(payment_id="pay_7Hn3vBc9WdKq2xLm4RtA")
        self.assertEqual(t.calls[0].path, "/v1/refunds/rf_Qm4xT2bLp9WcNs7KdE1a")
        self.assertEqual(t.calls[1].query, {"payment_id": ["pay_7Hn3vBc9WdKq2xLm4RtA"]})

    def test_webhook_endpoint_methods(self) -> None:
        created = dict(ENDPOINT, secret="whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw")
        client, t, _ = make_client(
            ok(created, 201),
            ok(ENDPOINT),
            ok([ENDPOINT], pagination={"has_more": False, "next_cursor": None}),
            ok(ENDPOINT),
            ok({"id": ENDPOINT["id"], "deleted": True}),
            ok(created),
            ok(created),
            ok(DELIVERY, 201),
            ok([DELIVERY], pagination={"has_more": False, "next_cursor": None}),
            ok(DELIVERY),
        )
        eid = ENDPOINT["id"]
        self.assertEqual(
            client.webhook_endpoints.create(url=ENDPOINT["url"], enabled_events=["payment.succeeded"])["secret"],
            created["secret"],
        )
        client.webhook_endpoints.retrieve(eid)
        self.assertEqual(len(client.webhook_endpoints.list()), 1)
        client.webhook_endpoints.update(eid, description=None, status="disabled")
        self.assertTrue(client.webhook_endpoints.delete(eid)["deleted"])
        client.webhook_endpoints.rotate_secret(eid)
        client.webhook_endpoints.rotate_secret(eid, expire_previous_in_hours=0)
        client.webhook_endpoints.send_test(eid)
        client.webhook_endpoints.list_deliveries(eid, status="failed", limit=5)
        client.webhook_deliveries.retry(DELIVERY["id"])

        got = [(c.method, c.path, c.json) for c in t.calls]
        self.assertEqual(
            got,
            [
                ("POST", "/v1/webhook_endpoints", {"url": ENDPOINT["url"], "enabled_events": ["payment.succeeded"], "description": None}),
                ("GET", f"/v1/webhook_endpoints/{eid}", None),
                ("GET", "/v1/webhook_endpoints", None),
                ("PATCH", f"/v1/webhook_endpoints/{eid}", {"description": None, "status": "disabled"}),
                ("DELETE", f"/v1/webhook_endpoints/{eid}", None),
                ("POST", f"/v1/webhook_endpoints/{eid}/rotate_secret", None),
                ("POST", f"/v1/webhook_endpoints/{eid}/rotate_secret", {"expire_previous_in_hours": 0}),
                ("POST", f"/v1/webhook_endpoints/{eid}/test", None),
                ("GET", f"/v1/webhook_endpoints/{eid}/deliveries", None),
                ("POST", f"/v1/webhook_deliveries/{DELIVERY['id']}/retry", None),
            ],
        )
        self.assertEqual(t.calls[8].query, {"status": ["failed"], "limit": ["5"]})
        # PATCH and bodiless POSTs still carry an Idempotency-Key; DELETE/GET don't.
        for i in (0, 3, 5, 6, 7, 9):
            self.assertIn("Idempotency-Key", t.calls[i].headers, i)
        for i in (1, 2, 4, 8):
            self.assertNotIn("Idempotency-Key", t.calls[i].headers, i)
        self.assertNotIn("Content-Type", t.calls[5].headers)  # rotate without a body

    def test_update_needs_a_field(self) -> None:
        client, t, _ = make_client()
        with self.assertRaises(ValueError):
            client.webhook_endpoints.update("we_x")
        self.assertEqual(t.calls, [])

    def test_events(self) -> None:
        client, t, _ = make_client(ok({"id": "evt_1"}), ok([], pagination={"has_more": False, "next_cursor": None}), ok([], pagination={"has_more": False, "next_cursor": None}))
        client.events.retrieve("evt_1")
        client.events.list(type="payment.*", created_after=datetime(2026, 12, 8, 15, 45, tzinfo=timezone(timedelta(hours=5, minutes=30))))
        client.events.list(created_after="2026-12-08T10:00:00Z")
        self.assertEqual(t.calls[0].path, "/v1/events/evt_1")
        self.assertEqual(t.calls[1].query, {"type": ["payment.*"], "created_after": ["2026-12-08T10:15:00.000Z"]})
        self.assertEqual(t.calls[2].query, {"created_after": ["2026-12-08T10:00:00Z"]})
        with self.assertRaises(ValueError):
            client.events.list(created_after=datetime(2026, 12, 8))  # naive


class PaginationTests(unittest.TestCase):
    def test_auto_paging_iter(self) -> None:
        p1, p2, p3 = (dict(PAYMENT, id=f"pay_{i}") for i in range(3))
        client, t, _ = make_client(
            ok([p1, p2], pagination={"has_more": True, "next_cursor": "c1"}),
            ok([p3], pagination={"has_more": False, "next_cursor": None}),
        )
        page = client.payments.list(status="succeeded", limit=2)
        self.assertTrue(page.has_more)
        self.assertEqual(page.next_cursor, "c1")
        self.assertEqual([p["id"] for p in page], ["pay_0", "pay_1"])
        ids = [p["id"] for p in page.auto_paging_iter()]
        self.assertEqual(ids, ["pay_0", "pay_1", "pay_2"])
        self.assertEqual(t.calls[1].query, {"status": ["succeeded"], "limit": ["2"], "cursor": ["c1"]})

    def test_start_from_cursor_and_next_page(self) -> None:
        client, t, _ = make_client(ok([REFUND], pagination={"has_more": False, "next_cursor": None}))
        page = client.refunds.list(cursor="abc")
        self.assertEqual(t.calls[0].query, {"cursor": ["abc"]})
        self.assertIsNone(page.next_page())
        self.assertEqual(page.request_id, "req_test")

    def test_missing_pagination_is_last_page(self) -> None:
        client, _, _ = make_client(ok([ENDPOINT]))
        page = client.webhook_endpoints.list()
        self.assertFalse(page.has_more)
        self.assertEqual(list(page.auto_paging_iter()), [ENDPOINT])


class ErrorMappingTests(unittest.TestCase):
    CASES = [
        (400, "VALIDATION_ERROR", klyziopay.InvalidRequestError),
        (401, "UNAUTHORIZED", klyziopay.AuthenticationError),
        (403, "ACCOUNT_NOT_APPROVED", klyziopay.PermissionDeniedError),
        (403, "PAYMENTS_NOT_ENABLED", klyziopay.PermissionDeniedError),
        (404, "NOT_FOUND", klyziopay.NotFoundError),
        (409, "IDEMPOTENCY_CONFLICT", klyziopay.ConflictError),
        (409, "REFUND_NOT_ALLOWED", klyziopay.ConflictError),
        (422, "SOMETHING_NEW", klyziopay.InvalidRequestError),
        (500, "INTERNAL_ERROR", klyziopay.APIError),
    ]

    def test_status_to_class(self) -> None:
        for status, code, cls in self.CASES:
            with self.subTest(code=code):
                client, t, sleeps = make_client(err(status, code, fields=[{"field": "amount", "issue": "too small"}]))
                with self.assertRaises(cls) as ctx:
                    client.payments.retrieve("pay_x")
                e = ctx.exception
                self.assertIsInstance(e, klyziopay.KlyzioPayError)
                self.assertEqual(e.code, code)
                self.assertEqual(e.http_status, status)
                self.assertEqual(e.message, "msg")
                self.assertEqual(e.detail, "detail")
                self.assertEqual(e.fields, [{"field": "amount", "issue": "too small"}])
                self.assertEqual(e.request_id, "req_err")
                self.assertEqual(len(t.calls), 1)  # never retried
                self.assertEqual(sleeps, [])

    def test_null_detail_and_empty_fields(self) -> None:
        client, _, _ = make_client(err(404, "NOT_FOUND", detail=None))
        with self.assertRaises(klyziopay.NotFoundError) as ctx:
            client.payments.retrieve("pay_x")
        self.assertIsNone(ctx.exception.detail)
        self.assertEqual(ctx.exception.fields, [])
        self.assertIn("NOT_FOUND", str(ctx.exception))

    def test_non_envelope_error(self) -> None:
        client, _, _ = make_client(HttpResponse(500, {"X-Request-Id": "req_h"}, b"<html>oops</html>"))
        with self.assertRaises(klyziopay.APIError) as ctx:
            client.payments.retrieve("pay_x")
        self.assertEqual(ctx.exception.code, "UNEXPECTED_RESPONSE")
        self.assertEqual(ctx.exception.http_status, 500)
        self.assertEqual(ctx.exception.request_id, "req_h")

    def test_non_envelope_success(self) -> None:
        client, _, _ = make_client(HttpResponse(200, {}, b"not json"))
        with self.assertRaises(klyziopay.APIError) as ctx:
            client.payments.retrieve("pay_x")
        self.assertEqual(ctx.exception.code, "UNEXPECTED_RESPONSE")


class RetryTests(unittest.TestCase):
    def test_retries_network_error_with_same_idempotency_key(self) -> None:
        client, t, sleeps = make_client(
            urllib.error.URLError("connection refused"),
            socket.timeout("timed out"),
            ok(PAYMENT, 201),
        )
        result = client.payments.create(amount=100, currency="INR", return_url="https://x.example")
        self.assertEqual(result["id"], PAYMENT["id"])
        self.assertEqual(len(t.calls), 3)
        keys = {c.headers["Idempotency-Key"] for c in t.calls}
        self.assertEqual(len(keys), 1)
        bodies = {c.body for c in t.calls}
        self.assertEqual(len(bodies), 1)
        self.assertEqual(len(sleeps), 2)

    def test_given_key_reused_on_retry(self) -> None:
        client, t, _ = make_client(err(503, "INTERNAL_ERROR"), ok(REFUND, 201))
        client.payments.refund("pay_x", idempotency_key="rf_order_1")
        self.assertEqual([c.headers["Idempotency-Key"] for c in t.calls], ["rf_order_1", "rf_order_1"])

    def test_retryable_statuses(self) -> None:
        for status in (429, 502, 503, 504):
            with self.subTest(status=status):
                client, t, sleeps = make_client(err(status, "X"), ok(PAYMENT))
                client.payments.retrieve("pay_x")
                self.assertEqual(len(t.calls), 2)
                self.assertEqual(len(sleeps), 1)

    def test_gives_up_after_max_retries(self) -> None:
        client, t, sleeps = make_client(err(429, "RATE_LIMITED"), err(429, "RATE_LIMITED"), err(429, "RATE_LIMITED"))
        with self.assertRaises(klyziopay.RateLimitError):
            client.payments.retrieve("pay_x")
        self.assertEqual(len(t.calls), 3)  # 1 + max_retries(2)
        self.assertEqual(len(sleeps), 2)

    def test_connection_error_after_retries(self) -> None:
        client, t, _ = make_client(
            ConnectionResetError("reset"), http.client.RemoteDisconnected("gone"), TimeoutError("slow"), max_retries=2
        )
        with self.assertRaises(klyziopay.APIConnectionError) as ctx:
            client.payments.retrieve("pay_x")
        self.assertEqual(ctx.exception.code, "CONNECTION_ERROR")
        self.assertIsNone(ctx.exception.http_status)
        self.assertEqual(len(t.calls), 3)

    def test_max_retries_zero(self) -> None:
        client, t, sleeps = make_client(err(503, "X"), max_retries=0)
        with self.assertRaises(klyziopay.APIError):
            client.payments.retrieve("pay_x")
        self.assertEqual((len(t.calls), sleeps), (1, []))

    def test_no_retry_for_settings_errors(self) -> None:
        for code in ("PAYMENTS_UNAVAILABLE", "WEBHOOKS_UNAVAILABLE"):
            with self.subTest(code=code):
                client, t, _ = make_client(err(503, code))
                with self.assertRaises(klyziopay.APIError):
                    client.events.list()
                self.assertEqual(len(t.calls), 1)

    def test_provider_error_not_retried_on_write_but_retried_on_read(self) -> None:
        client, t, _ = make_client(err(502, "PROVIDER_ERROR"))
        with self.assertRaises(klyziopay.APIError) as ctx:
            client.payments.create(amount=100, currency="INR", return_url="https://x.example")
        self.assertEqual(ctx.exception.code, "PROVIDER_ERROR")
        self.assertEqual(len(t.calls), 1)
        client, t, _ = make_client(err(502, "PROVIDER_ERROR"), ok(PAYMENT))
        client.payments.retrieve("pay_x")
        self.assertEqual(len(t.calls), 2)

    def test_backoff_is_exponential_with_jitter(self) -> None:
        client, _, _ = make_client()
        req = client._requestor
        req._rand = lambda: 1.0
        self.assertEqual([req.retry_delay(n, None) for n in (1, 2, 3, 4, 5, 6)], [0.5, 1.0, 2.0, 4.0, 8.0, 8.0])
        req._rand = lambda: 0.0
        self.assertEqual([req.retry_delay(n, None) for n in (1, 2, 3)], [0.25, 0.5, 1.0])

    def test_retry_after_seconds_is_honoured(self) -> None:
        client, _, sleeps = make_client(err(429, "RATE_LIMITED", headers={"Retry-After": "7"}), ok(PAYMENT))
        client.payments.retrieve("pay_x")
        self.assertEqual(sleeps, [7.0])

    def test_retry_after_case_insensitive_and_http_date(self) -> None:
        client, _, sleeps = make_client(err(503, "X", headers={"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"}), ok(PAYMENT))
        client.payments.retrieve("pay_x")
        self.assertEqual(sleeps, [0.0])  # a date in the past: retry now

    def test_long_retry_after_raises_instead_of_waiting(self) -> None:
        client, t, sleeps = make_client(err(429, "RATE_LIMITED", headers={"Retry-After": "3600"}))
        with self.assertRaises(klyziopay.RateLimitError):
            client.payments.retrieve("pay_x")
        self.assertEqual((len(t.calls), sleeps), (1, []))

    def test_parse_retry_after(self) -> None:
        self.assertEqual(parse_retry_after("2"), 2.0)
        self.assertEqual(parse_retry_after("1.5"), 1.5)
        self.assertIsNone(parse_retry_after("-1"))
        self.assertIsNone(parse_retry_after("soon"))
        self.assertIsNone(parse_retry_after(None))
        self.assertAlmostEqual(parse_retry_after("Thu, 01 Jan 1970 00:00:10 GMT", now=4.0), 6.0)


class PackageTests(unittest.TestCase):
    def test_public_names(self) -> None:
        for name in klyziopay.__all__:
            self.assertTrue(hasattr(klyziopay, name), name)
        self.assertEqual(klyziopay.__version__, "0.1.0")


if __name__ == "__main__":
    unittest.main()
