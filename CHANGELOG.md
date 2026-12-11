# Changelog

All notable changes to the `klyziopay` Python SDK. The SDK follows [Semantic Versioning](https://semver.org/):
breaking changes to the public API need a new major version.

## Unreleased

### Added
- Types: `WebhookEndpoint` `kind` and `last_seen_at`; `WebhookDelivery` `last_response_body` and `last_response_ms`
  (all optional; KlyzioPay development#88).
- README: testing webhooks on your machine with the KlyzioPay CLI (`npx @klyziopay/node listen`).

## 0.1.0 (2026-12-08)

First version. Not published to PyPI yet.

### Added
- `KlyzioPay(api_key, base_url=..., timeout=30, max_retries=2)` client. `base_url` is required. The API key
  must be a secret key (`kp_test_sk_…` / `kp_live_sk_…`); `client.mode` is `"test"` or `"live"`.
- `client.payments`: `create`, `retrieve`, `list`, `refund`. `list` filters: `status`, `refund` (`any`, `in_progress`, `partial`,
  `full`), `q`.
- `client.refunds`: `retrieve`, `list`.
- `client.webhook_endpoints`: `create`, `retrieve`, `list`, `update`, `delete`, `rotate_secret`, `send_test`,
  `list_deliveries`.
- `client.webhook_deliveries.retry`.
- `client.events`: `retrieve`, `list`.
- `ListPage` with `data`, `has_more`, `next_cursor`, `next_page()` and `auto_paging_iter()`.
- Automatic `Idempotency-Key` (`sdk_<uuid4>`) on every `POST` and `PATCH`, reused on the SDK's own retries.
- Retries with exponential backoff and jitter on network errors, timeouts, 429, 502, 503 and 504, honouring
  `Retry-After`.
- Errors: `KlyzioPayError` and `InvalidRequestError`, `AuthenticationError`, `PermissionDeniedError`,
  `NotFoundError`, `ConflictError`, `RateLimitError`, `APIError`, `APIConnectionError`,
  `SignatureVerificationError`.
- Webhook verification (Standard Webhooks `v1` signatures): `client.webhooks.construct_event`,
  `verify_signature`, `generate_test_headers`, and the standalone `klyziopay.Webhook(secret)`.
- `TypedDict` types in `klyziopay.types` and a `py.typed` marker. Payments include the optional `amount_refund_pending`,
  refunds the optional `adjusted_at`.
- No runtime dependencies (standard library only). Python 3.11 or newer.
