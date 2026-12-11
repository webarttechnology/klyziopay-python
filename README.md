# KlyzioPay Python SDK

The official server SDK for the KlyzioPay API: take payments, refund them, manage webhook endpoints, read events
and verify the webhooks KlyzioPay sends you.

- Python **3.11 or newer**.
- **No dependencies**: only the Python standard library.
- Fully typed (`py.typed`, `TypedDict` objects in `klyziopay.types`).

> Use this SDK on your **server** only. It needs a secret API key, which must never reach a browser or app.

## Install

```bash
pip install klyziopay
```

## Configure

```python
import os
import klyziopay

client = klyziopay.KlyzioPay(
    os.environ["KLYZIOPAY_SECRET_KEY"],      # kp_test_sk_… or kp_live_sk_…
    base_url=os.environ["KLYZIOPAY_API_URL"],  # YOUR_API_BASE_URL, the API address KlyzioPay gave you. Required. The SDK adds /v1
    timeout=30,                               # seconds per HTTP attempt (default 30)
    max_retries=2,                            # extra attempts on network errors, 429, 502, 503, 504 (default 2)
)

client.mode  # "test" or "live", from the key
```

| Option | Default | Notes |
|---|---|---|
| `api_key` | required | A **secret** key from the dashboard (**Developers › API keys**). `kp_test_sk_…` is test mode (no real money), `kp_live_sk_…` is live mode. Anything else raises `ValueError` |
| `base_url` | required | The API origin your account was given, `YOUR_API_BASE_URL`. Missing raises `ValueError`. `/v1` is added for you (a URL that already ends in `/v1` is used as is) |
| `timeout` | `30` | Seconds to wait for each HTTP attempt |
| `max_retries` | `2` | Extra attempts after a retryable failure. `0` turns retries off |

Test and live data are separate: a test key never sees live payments, and the reverse.

Every method takes **keyword arguments** and returns the API's `data` as plain `dict`s and `list`s parsed from
JSON. Empty values follow the API's rules everywhere: an empty object is `None` (never `{}`) and an empty list is
`[]` (never `None`). New fields may appear in later versions, so ignore keys you don't know.

---

## Payments

Statuses: `created`, `pending`, `succeeded`, `failed`, `cancelled`. Amounts are integers in **minor units**
(`49900` = ₹499.00). Currencies: `INR`, `USD`, `EUR`, `GBP`.

### Create a payment

```python
payment = client.payments.create(
    amount=49900,
    currency="INR",
    return_url="https://your-site.example/thanks",
    reference="order_1042",                    # optional: your order id
    description="2 × T-shirt",                 # optional
    customer={"name": "Ananya Iyer", "email": "ananya@example.com", "phone": None},  # optional, or None
    idempotency_key="order_1042_1",            # optional, see Idempotency
)
redirect_to = payment["checkout_url"]          # send the customer's browser here
```

The customer comes back to `return_url?payment_id=pay_…&status=…`. Treat that `status` as a hint only.

### Retrieve a payment

```python
payment = client.payments.retrieve("pay_7Hn3vBc9WdKq2xLm4RtA")
if payment["status"] == "succeeded":
    ...  # ship the order
```

Always confirm a payment from your server (or from a verified webhook) before you ship.

### List payments

```python
page = client.payments.list(status="succeeded", q="order_10", limit=25)
for payment in page.auto_paging_iter():
    print(payment["id"], payment["amount"])
```

Filters: `status`, `refund`, `q` (exact payment id, or part of your `reference` or the customer's email), `limit`
(1–100, default 25), `cursor`.

`refund` returns only payments with refunds: `"any"`; `"in_progress"` (a refund isn't complete yet); `"partial"` /
`"full"` (complete refunds only, part or all of the amount). Refunds stay in progress until the payment network
completes them; the payment's `amount_refund_pending` shows how much is still on the way.

```python
pending = client.payments.list(refund="in_progress")
```

### Refund a payment

```python
refund = client.payments.refund("pay_7Hn3vBc9WdKq2xLm4RtA")                      # everything left
refund = client.payments.refund("pay_7Hn3vBc9WdKq2xLm4RtA", amount=20000,
                                reason="One item returned", idempotency_key="refund_order_1042_1")
refund["status"]  # "pending", "succeeded" or "failed": a refund that didn't succeed is still returned
```

## Refunds

```python
refund = client.refunds.retrieve("rf_Qm4xT2bLp9WcNs7KdE1a")
page = client.refunds.list(payment_id="pay_7Hn3vBc9WdKq2xLm4RtA", status="succeeded", limit=25)
```

Refund statuses: `pending`, `succeeded`, `failed`.

---

## Webhook endpoints

KlyzioPay `POST`s a signed event to your endpoint whenever a payment or refund changes status.

```python
endpoint = client.webhook_endpoints.create(
    url="https://your-site.example/webhooks/klyziopay",
    enabled_events=["payment.succeeded", "payment.failed", "refund.succeeded"],  # or ["*"]
    description="Order service",
)
secret = endpoint["secret"]  # "whsec_…" shown only now (and on rotate): store it safely

client.webhook_endpoints.retrieve(endpoint["id"])
client.webhook_endpoints.list()                       # at most 16 per mode, has_more is always False
client.webhook_endpoints.update(endpoint["id"], enabled_events=["*"], description=None)  # None clears
client.webhook_endpoints.update(endpoint["id"], status="disabled")  # or "enabled"
client.webhook_endpoints.delete(endpoint["id"])       # {"id": "we_…", "deleted": True}

rotated = client.webhook_endpoints.rotate_secret(endpoint["id"], expire_previous_in_hours=24)  # 0–72
rotated["secret"]  # the new secret; the old one keeps signing until secret_rotation_expires_at

delivery = client.webhook_endpoints.send_test(endpoint["id"])   # queues a webhook_endpoint.test event
page = client.webhook_endpoints.list_deliveries(endpoint["id"], status="failed", limit=25)
client.webhook_deliveries.retry(delivery["id"])                 # send a failed/pending delivery now
```

`update` changes only the arguments you pass. Passing none raises `ValueError`.

Event types: `payment.created`, `payment.pending`, `payment.succeeded`, `payment.failed`, `payment.cancelled`,
`refund.created`, `refund.succeeded`, `refund.failed`, and `webhook_endpoint.test`. New types may be added,
so ignore types you don't know.

## Events

Every event is kept for 30 days. Use the list to catch up after downtime.

```python
from datetime import datetime, timedelta, timezone

event = client.events.retrieve("evt_8sKq2LmN4pR7tV1xZ3bC5dF6")
since = datetime.now(timezone.utc) - timedelta(hours=6)
for event in client.events.list(type="payment.*", created_after=since).auto_paging_iter():
    handle(event)
```

`created_after` takes an ISO 8601 string or a timezone-aware `datetime` (a naive one raises `ValueError`).

---

## Receiving webhooks

Each webhook carries `webhook-id`, `webhook-timestamp` and `webhook-signature` headers (the open
[Standard Webhooks](https://www.standardwebhooks.com/) scheme). `construct_event` checks the signature and that the
timestamp is within 5 minutes of your clock, then returns the parsed event. It raises
`klyziopay.SignatureVerificationError` otherwise: answer **400** in that case.

Rules for a correct handler:
- Pass the **raw request body** (bytes) exactly as received. Parsed and re-serialised JSON won't verify.
- Answer **2xx within 15 seconds**, then do slow work in the background. Anything else is retried.
- Events can arrive **more than once** and **out of order**: skip `event["id"]` values you've already handled and
  use `event["data"]["object"]["status"]` rather than the order of arrival.
- Headers are looked up case-insensitively. Framework header objects, plain dicts, Django's `request.META` and
  ASGI raw header lists all work.

You don't need an API key to verify webhooks:

```python
wh = klyziopay.Webhook(os.environ["KLYZIOPAY_WEBHOOK_SECRET"])
event = wh.construct_event(raw_body, headers)    # or wh.verify_signature(raw_body, headers) -> bool
```

The same functions are on the client, with the secret passed per call:
`client.webhooks.construct_event(payload, headers, secret, tolerance=300)`,
`client.webhooks.verify_signature(payload, headers, secret, tolerance=300)` and
`client.webhooks.generate_test_headers(payload, secret, msg_id=None, timestamp=None)`.

### Flask

```python
import os
import klyziopay
from flask import Flask, request

app = Flask(__name__)
webhook = klyziopay.Webhook(os.environ["KLYZIOPAY_WEBHOOK_SECRET"])

@app.post("/webhooks/klyziopay")
def klyziopay_webhook():
    try:
        event = webhook.construct_event(request.get_data(), request.headers)
    except klyziopay.SignatureVerificationError:
        return "invalid signature", 400
    if event["type"] == "payment.succeeded":
        fulfil_order(event["data"]["object"]["reference"])
    return "", 200
```

### Django

```python
import os
import klyziopay
from django.http import HttpResponse, HttpResponseBadRequest
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

webhook = klyziopay.Webhook(os.environ["KLYZIOPAY_WEBHOOK_SECRET"])

@csrf_exempt
@require_POST
def klyziopay_webhook(request):
    try:
        event = webhook.construct_event(request.body, request.headers)
    except klyziopay.SignatureVerificationError:
        return HttpResponseBadRequest("invalid signature")
    if event["type"] == "payment.succeeded":
        fulfil_order(event["data"]["object"]["reference"])
    return HttpResponse(status=200)
```

### FastAPI

```python
import os
import klyziopay
from fastapi import FastAPI, HTTPException, Request, Response

app = FastAPI()
webhook = klyziopay.Webhook(os.environ["KLYZIOPAY_WEBHOOK_SECRET"])

@app.post("/webhooks/klyziopay")
async def klyziopay_webhook(request: Request):
    raw_body = await request.body()  # the raw bytes, not a parsed model
    try:
        event = webhook.construct_event(raw_body, request.headers)
    except klyziopay.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="invalid signature")
    if event["type"] == "payment.succeeded":
        fulfil_order(event["data"]["object"]["reference"])
    return Response(status_code=200)
```

### Testing your handler

```python
import json

payload = json.dumps({"id": "evt_test", "type": "payment.succeeded", "mode": "test",
                      "created_at": "2026-12-08T10:15:02.113Z", "data": {"object": {"id": "pay_test"}}})
headers = klyziopay.Webhook(secret).generate_test_headers(payload)
# POST payload with these headers to your handler: it verifies like a real webhook.
```

### Secret rotation

While a secret is being rotated, each webhook carries two `v1` signatures (new and old secret). Either secret
verifies, so deploy the new secret any time during the overlap.

---

## Testing webhooks on your machine

KlyzioPay can't reach `localhost`. The KlyzioPay CLI (it ships with the Node.js SDK and needs Node.js 22+, whatever
language your server uses) fetches your **test-mode** webhooks and forwards them, signed, to your local server. Every
call and your server's answer are printed, and also shown in the dashboard:

```bash
export KLYZIOPAY_SECRET_KEY=kp_test_sk_...
export KLYZIOPAY_API_URL=YOUR_API_BASE_URL
npx @klyziopay/node listen --forward-to localhost:8000/webhooks/klyziopay
# > Your webhook signing secret is whsec_... (^C to quit)
# 2026-12-11 10:00:01   --> payment.succeeded [evt_...]
# 2026-12-11 10:00:01  <--  [200] POST http://localhost:8000/webhooks/klyziopay [evt_...] 84 ms

# In another terminal: make an event happen
npx @klyziopay/node trigger payment.succeeded
```

Use the printed `whsec_…` secret as your webhook secret while testing. `trigger` supports `payment.created`,
`payment.succeeded`, `payment.failed`, `payment.cancelled`, `refund.created`, `refund.succeeded` and `refund.failed`.
Live keys are refused. Deliveries also carry `last_response_body` (first 2 KB of your server's answer) and
`last_response_ms`.

## Errors

Every API error raises a `klyziopay.KlyzioPayError` subclass:

| Exception | HTTP | Example codes |
|---|---|---|
| `InvalidRequestError` | 400 (and other 4xx) | `VALIDATION_ERROR` |
| `AuthenticationError` | 401 | `UNAUTHORIZED` |
| `PermissionDeniedError` | 403 | `FORBIDDEN`, `ACCOUNT_NOT_APPROVED`, `PAYMENTS_NOT_ENABLED` |
| `NotFoundError` | 404 | `NOT_FOUND` |
| `ConflictError` | 409 | `CONFLICT`, `IDEMPOTENCY_CONFLICT`, `REFUND_NOT_ALLOWED`, `WEBHOOK_ENDPOINT_LIMIT` |
| `RateLimitError` | 429 | `RATE_LIMITED` |
| `APIError` | 5xx | `INTERNAL_ERROR`, `PROVIDER_ERROR`, `PAYMENTS_UNAVAILABLE`, `WEBHOOKS_UNAVAILABLE` |
| `APIConnectionError` | none | The API couldn't be reached (network error or timeout) |
| `SignatureVerificationError` | none | A webhook didn't verify |

Each error has:

| Attribute | Meaning |
|---|---|
| `code` | Stable code. **Branch on this**, never on the text |
| `message` | Friendly text, safe to show to your customer |
| `detail` | Technical reason for logs and developers (`None` if none). Never show it to end users |
| `fields` | Field problems, e.g. `[{"field": "amount", "issue": "…"}]`, `[]` if none |
| `request_id` | Quote it when contacting support |
| `http_status` | The HTTP status, `None` for connection and signature errors |

```python
try:
    client.payments.refund(payment_id, amount=20000)
except klyziopay.ConflictError as e:
    if e.code == "REFUND_NOT_ALLOWED":
        show(e.message)
    else:
        raise
except klyziopay.InvalidRequestError as e:
    for f in e.fields:
        print(f["field"], f["issue"])
except klyziopay.KlyzioPayError as e:
    log.error("KlyzioPay error %s (%s): %s", e.code, e.request_id, e.detail)
    raise
```

The SDK adds three codes of its own: `CONNECTION_ERROR` (`APIConnectionError`), `UNEXPECTED_RESPONSE` (the server
answered with something that isn't a KlyzioPay response, e.g. a proxy error page) and
`SIGNATURE_VERIFICATION_FAILED` (`SignatureVerificationError`).

## Retries

The SDK retries a request up to `max_retries` times (default 2) when:
- the network fails or the attempt times out;
- the API answers **429, 502, 503 or 504**.

It waits with exponential backoff and jitter (about 0.5 s, 1 s, 2 s … up to 8 s). When the answer has a
`Retry-After` header, the SDK waits that long instead; if it asks for more than 60 seconds, the error is raised
straight away so you can decide. Other 4xx errors are never retried.

Two cases are not retried because the answer can't change: `PAYMENTS_UNAVAILABLE` / `WEBHOOKS_UNAVAILABLE`
(a server setting), and `PROVIDER_ERROR` on a `POST`/`PATCH` (the result is stored under the idempotency key;
retry later with a **new** key).

## Idempotency

Every `POST` and `PATCH` sends an `Idempotency-Key` header. If you don't pass `idempotency_key=`, the SDK
generates one (`sdk_<uuid4>`) per method call and reuses it on its own retries, so a retry can never create a
second payment or refund.

To be safe across **your** retries too (a crash, a re-queued job), pass your own key built from your order id:
`idempotency_key="order_1042_1"` (8–100 letters, digits, `-` or `_`). The same key with the same body returns
the first result; the same key with a different body raises `ConflictError` with code `IDEMPOTENCY_CONFLICT`.

## Pagination

List methods return a `klyziopay.ListPage`:

```python
page = client.payments.list(limit=100)
page.data          # this page's items ([] when none)
page.has_more      # True if there is another page
page.next_cursor   # pass as cursor= to get the next page (None on the last page)
page.next_page()   # the next ListPage, or None

for payment in page.auto_paging_iter():   # every item on every page, fetched as needed
    ...
```

Iterating the page itself (`for p in page`) covers only the current page.

## Types

```python
from klyziopay.types import Event, Payment, Refund, WebhookDelivery, WebhookEndpoint

def on_paid(payment: Payment) -> None:
    print(payment["amount"], payment["currency"])
```

These are `TypedDict`s for type checkers; at runtime every object is a plain `dict`.

## Development

```bash
PYTHONPATH=src python -m unittest discover -s tests -t .
```

The tests use only the standard library (`unittest`) and never reach the network (one test starts a local
HTTP server on `127.0.0.1`).

Releasing a new version: see [RELEASING.md](RELEASING.md).

## License

MIT. See [LICENSE](LICENSE).
