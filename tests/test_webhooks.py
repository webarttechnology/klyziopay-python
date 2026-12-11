from __future__ import annotations

import base64
import json
import time
import unittest

import klyziopay
from klyziopay import SignatureVerificationError, Webhook
from tests.helpers import make_client

SECRET = "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw"
OTHER_SECRET = "whsec_" + base64.b64encode(b"another-secret-of-32-bytes-long!").decode()

EVENT = {
    "id": "evt_8sKq2LmN4pR7tV1xZ3bC5dF6",
    "type": "payment.succeeded",
    "mode": "test",
    "created_at": "2026-12-08T10:15:02.113Z",
    "data": {"object": {"id": "pay_3fA9kL2mN8pQ4rS6tU1v", "status": "succeeded", "customer": None, "refunds": []}},
}
BODY = json.dumps(EVENT, separators=(",", ":")).encode()


class KnownAnswerTests(unittest.TestCase):
    """Fixed vector from the Standard Webhooks reference libraries (secret, id, timestamp, body, signature)."""

    MSG_ID = "msg_p5jXN8AQM9LWM0D4loKWxJek"
    TIMESTAMP = 1614265330
    PAYLOAD = '{"test": 2432232314}'
    SIGNATURE = "v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OE="

    def headers(self) -> dict:
        return {"webhook-id": self.MSG_ID, "webhook-timestamp": str(self.TIMESTAMP), "webhook-signature": self.SIGNATURE}

    def test_sign_matches_vector(self) -> None:
        self.assertEqual(Webhook(SECRET).sign(self.MSG_ID, self.TIMESTAMP, self.PAYLOAD), self.SIGNATURE)

    def test_verify_vector(self) -> None:
        event = Webhook(SECRET).construct_event(self.PAYLOAD, self.headers(), now=self.TIMESTAMP + 10)
        self.assertEqual(event, {"test": 2432232314})

    def test_secret_without_prefix(self) -> None:
        self.assertEqual(Webhook(SECRET[len("whsec_"):]).sign(self.MSG_ID, self.TIMESTAMP, self.PAYLOAD), self.SIGNATURE)


class VerifyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = int(time.time())
        self.wh = Webhook(SECRET)
        self.headers = self.wh.generate_test_headers(BODY, msg_id=EVENT["id"], timestamp=self.now)

    def test_valid_bytes(self) -> None:
        event = self.wh.construct_event(BODY, self.headers)
        self.assertEqual(event, EVENT)
        self.assertIsNone(event["data"]["object"]["customer"])
        self.assertEqual(event["data"]["object"]["refunds"], [])

    def test_valid_str_and_bytearray(self) -> None:
        self.assertEqual(self.wh.construct_event(BODY.decode(), self.headers), EVENT)
        self.assertTrue(self.wh.verify_signature(bytearray(BODY), self.headers))

    def test_non_ascii_body_bytes_vs_str(self) -> None:
        body = json.dumps({"id": "evt_1", "note": "₹499 — Ananya"}, ensure_ascii=False)
        headers = self.wh.generate_test_headers(body, msg_id="evt_1", timestamp=self.now)
        self.assertTrue(self.wh.verify_signature(body.encode("utf-8"), headers))
        self.assertTrue(self.wh.verify_signature(body, headers))

    def test_generated_headers(self) -> None:
        h = self.wh.generate_test_headers(BODY)
        self.assertRegex(h["webhook-id"], r"^evt_[0-9a-f]{24}$")
        self.assertTrue(h["webhook-signature"].startswith("v1,"))
        self.assertLessEqual(abs(int(h["webhook-timestamp"]) - time.time()), 5)

    def test_wrong_secret(self) -> None:
        with self.assertRaises(SignatureVerificationError) as ctx:
            Webhook(OTHER_SECRET).construct_event(BODY, self.headers)
        self.assertEqual(ctx.exception.code, "SIGNATURE_VERIFICATION_FAILED")
        self.assertIsInstance(ctx.exception, klyziopay.KlyzioPayError)
        self.assertFalse(Webhook(OTHER_SECRET).verify_signature(BODY, self.headers))

    def test_tampered_body(self) -> None:
        tampered = BODY.replace(b"succeeded", b"failed000")
        self.assertFalse(self.wh.verify_signature(tampered, self.headers))
        reserialised = json.dumps(json.loads(BODY)).encode()  # adds spaces: must fail
        self.assertFalse(self.wh.verify_signature(reserialised, self.headers))

    def test_tampered_id_or_timestamp(self) -> None:
        self.assertFalse(self.wh.verify_signature(BODY, dict(self.headers, **{"webhook-id": "evt_other"})))
        self.assertFalse(self.wh.verify_signature(BODY, dict(self.headers, **{"webhook-timestamp": str(self.now - 1)})))

    def test_stale_and_future_timestamp(self) -> None:
        old = self.wh.generate_test_headers(BODY, msg_id="evt_1", timestamp=self.now - 301)
        future = self.wh.generate_test_headers(BODY, msg_id="evt_1", timestamp=self.now + 301)
        for headers in (old, future):
            with self.assertRaises(SignatureVerificationError) as ctx:
                self.wh.verify(BODY, headers, now=self.now)
            self.assertIn("300 seconds", ctx.exception.detail or "")
        edge = self.wh.generate_test_headers(BODY, msg_id="evt_1", timestamp=self.now - 300)
        self.assertTrue(self.wh.verify_signature(BODY, edge, now=self.now))
        # A custom tolerance
        self.assertTrue(self.wh.verify_signature(BODY, old, tolerance=600, now=self.now))

    def test_bad_timestamp(self) -> None:
        for ts in ("abc", "-5", "1.5", "²"):
            with self.subTest(ts=ts):
                self.assertFalse(self.wh.verify_signature(BODY, dict(self.headers, **{"webhook-timestamp": ts})))

    def test_multiple_signatures_rotation(self) -> None:
        old_sig = Webhook(OTHER_SECRET).sign(EVENT["id"], self.now, BODY)
        new_sig = self.headers["webhook-signature"]
        for combined in (f"{new_sig} {old_sig}", f"{old_sig} {new_sig}", f"v1a,abc {old_sig}  {new_sig}"):
            with self.subTest(combined=combined):
                headers = dict(self.headers, **{"webhook-signature": combined})
                self.assertTrue(self.wh.verify_signature(BODY, headers))
                self.assertTrue(Webhook(OTHER_SECRET).verify_signature(BODY, headers))
        only_other = dict(self.headers, **{"webhook-signature": "v2a,xyz v1a,abc"})
        with self.assertRaises(SignatureVerificationError) as ctx:
            self.wh.verify(BODY, only_other)
        self.assertIn("no v1 signature", ctx.exception.detail or "")

    def test_missing_headers(self) -> None:
        for name in ("webhook-id", "webhook-timestamp", "webhook-signature"):
            with self.subTest(name=name):
                headers = {k: v for k, v in self.headers.items() if k != name}
                with self.assertRaises(SignatureVerificationError) as ctx:
                    self.wh.verify(BODY, headers)
                self.assertIn(name, ctx.exception.detail or "")
        with self.assertRaises(SignatureVerificationError):
            self.wh.verify(BODY, {})

    def test_case_insensitive_headers(self) -> None:
        upper = {k.upper(): v for k, v in self.headers.items()}
        title = {"Webhook-Id": self.headers["webhook-id"], "Webhook-Timestamp": self.headers["webhook-timestamp"], "Webhook-Signature": self.headers["webhook-signature"]}
        self.assertTrue(self.wh.verify_signature(BODY, upper))
        self.assertTrue(self.wh.verify_signature(BODY, title))

    def test_wsgi_meta_and_asgi_raw_headers(self) -> None:
        meta = {
            "HTTP_WEBHOOK_ID": self.headers["webhook-id"],
            "HTTP_WEBHOOK_TIMESTAMP": self.headers["webhook-timestamp"],
            "HTTP_WEBHOOK_SIGNATURE": self.headers["webhook-signature"],
            "CONTENT_TYPE": "application/json",
        }
        self.assertTrue(self.wh.verify_signature(BODY, meta))
        raw = [(k.encode(), v.encode()) for k, v in self.headers.items()]
        self.assertTrue(self.wh.verify_signature(BODY, raw))
        listed = {k: [v] for k, v in self.headers.items()}
        self.assertTrue(self.wh.verify_signature(BODY, listed))

    def test_valid_signature_but_not_json(self) -> None:
        headers = self.wh.generate_test_headers(b"not json", msg_id="evt_1")
        self.assertTrue(self.wh.verify_signature(b"not json", headers))
        with self.assertRaises(SignatureVerificationError):
            self.wh.construct_event(b"not json", headers)
        headers = self.wh.generate_test_headers(b"[1,2]", msg_id="evt_1")
        with self.assertRaises(SignatureVerificationError):
            self.wh.construct_event(b"[1,2]", headers)

    def test_bad_secret_and_payload_type(self) -> None:
        for bad in ("", "whsec_", "whsec_!!!notbase64"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Webhook(bad)
        with self.assertRaises(TypeError):
            self.wh.verify_signature({"a": 1}, self.headers)  # type: ignore[arg-type]

    def test_repr_hides_secret(self) -> None:
        self.assertNotIn("MfKQ", repr(self.wh))


class ClientWebhooksTests(unittest.TestCase):
    def test_client_helpers(self) -> None:
        client, transport, _ = make_client()
        headers = client.webhooks.generate_test_headers(BODY, SECRET, msg_id=EVENT["id"])
        self.assertEqual(client.webhooks.construct_event(BODY, headers, SECRET), EVENT)
        self.assertTrue(client.webhooks.verify_signature(BODY, headers, SECRET))
        self.assertFalse(client.webhooks.verify_signature(BODY, headers, OTHER_SECRET))
        with self.assertRaises(SignatureVerificationError):
            client.webhooks.construct_event(BODY, headers, OTHER_SECRET)
        self.assertEqual(transport.calls, [])  # no network


if __name__ == "__main__":
    unittest.main()
