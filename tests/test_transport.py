"""The default urllib transport against a local stdlib HTTP server (loopback only, no outside network)."""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import klyziopay
from tests.helpers import API_KEY, PAYMENT


class _Handler(BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *args) -> None:  # keep test output quiet
        pass

    def _send(self, status: int, body: dict, headers: dict | None = None) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        _Handler.seen.append(("GET", self.path, dict(self.headers), None))
        if self.path.startswith("/v1/payments/pay_missing"):
            self._send(404, {"success": False, "error": {"code": "NOT_FOUND", "message": "We couldn't find what you were looking for.", "detail": "No payment with id 'pay_missing'.", "fields": [], "request_id": "req_404"}})
        elif self.path.startswith("/v1/payments/pay_redirect"):
            self.send_response(302)
            self.send_header("Location", "http://example.invalid/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self._send(200, {"success": True, "data": PAYMENT, "meta": {"request_id": "req_ok"}})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        _Handler.seen.append(("POST", self.path, dict(self.headers), body))
        self._send(201, {"success": True, "data": PAYMENT, "meta": {"request_id": "req_ok"}})


class UrllibTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.client = klyziopay.KlyzioPay(
            API_KEY, base_url=f"http://127.0.0.1:{cls.server.server_port}", timeout=5, max_retries=0
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        _Handler.seen.clear()

    def test_get_success(self) -> None:
        self.assertEqual(self.client.payments.retrieve("pay_ok"), PAYMENT)
        method, path, headers, _ = _Handler.seen[0]
        self.assertEqual((method, path), ("GET", "/v1/payments/pay_ok"))
        self.assertEqual(headers["Authorization"], f"Bearer {API_KEY}")
        self.assertTrue(headers["User-Agent"].startswith("klyziopay-python/0.1.0"))

    def test_post_body_and_headers(self) -> None:
        self.client.payments.create(amount=49900, currency="INR", return_url="https://x.example", idempotency_key="order_1_1")
        method, path, headers, body = _Handler.seen[0]
        self.assertEqual((method, path), ("POST", "/v1/payments"))
        self.assertEqual(headers["Idempotency-Key"], "order_1_1")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(json.loads(body)["amount"], 49900)

    def test_post_without_body(self) -> None:
        self.client.webhook_endpoints.send_test("we_1")
        method, path, headers, body = _Handler.seen[0]
        self.assertEqual((method, path, body), ("POST", "/v1/webhook_endpoints/we_1/test", None))
        self.assertNotIn("Content-Type", headers)
        self.assertIn("Idempotency-Key", headers)

    def test_http_error_is_mapped(self) -> None:
        with self.assertRaises(klyziopay.NotFoundError) as ctx:
            self.client.payments.retrieve("pay_missing")
        self.assertEqual(ctx.exception.request_id, "req_404")
        self.assertEqual(ctx.exception.http_status, 404)

    def test_redirect_not_followed(self) -> None:
        with self.assertRaises(klyziopay.KlyzioPayError) as ctx:
            self.client.payments.retrieve("pay_redirect")
        self.assertEqual(ctx.exception.http_status, 302)
        self.assertEqual(len(_Handler.seen), 1)

    def test_connection_refused(self) -> None:
        dead = klyziopay.KlyzioPay(API_KEY, base_url="http://127.0.0.1:1", timeout=2, max_retries=1, sleep=lambda s: None)
        with self.assertRaises(klyziopay.APIConnectionError) as ctx:
            dead.payments.retrieve("pay_x")
        self.assertIn("2 attempt(s)", ctx.exception.detail or "")


if __name__ == "__main__":
    unittest.main()
