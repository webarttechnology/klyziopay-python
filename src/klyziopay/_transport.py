"""The HTTP transport: one function that sends a request and returns the raw answer.

The default uses ``urllib.request`` from the standard library. Tests (or apps that want their own HTTP
stack) pass any callable with the same signature as :data:`Transport` to ``KlyzioPay(transport=...)``.

A transport must:
- return an :class:`HttpResponse` for every HTTP answer, including 4xx and 5xx;
- raise ``OSError`` (``urllib.error.URLError``, ``TimeoutError``, ``ConnectionError`` …) or
  ``http.client.HTTPException`` when no HTTP answer was received. The SDK retries those.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from typing import Callable, Mapping, NamedTuple, Optional


class HttpResponse(NamedTuple):
    status: int
    #: Response headers. Looked up case-insensitively by the SDK.
    headers: Mapping[str, str]
    body: bytes


#: ``transport(method, url, headers, body, timeout) -> HttpResponse``
Transport = Callable[[str, str, Mapping[str, str], Optional[bytes], float], HttpResponse]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The API never redirects. Don't follow a redirect with the API key attached."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def urllib_transport(
    method: str, url: str, headers: Mapping[str, str], body: Optional[bytes], timeout: float
) -> HttpResponse:
    request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    try:
        with _opener.open(request, timeout=timeout) as response:
            return HttpResponse(response.status, dict(response.headers.items()), response.read())
    except urllib.error.HTTPError as err:  # 4xx / 5xx (and unfollowed 3xx) still carry an answer
        try:
            data = err.read()
        finally:
            err.close()
        return HttpResponse(err.code, dict(err.headers.items()) if err.headers else {}, data)
