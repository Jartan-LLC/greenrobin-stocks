"""One logical request: build it, send it, follow its redirects, and map a transport failure.

``build_request`` is the only place a request is built and ``send_following`` the only one
that sends, so the settings, the session hook, retries and records each attach at one point.
``attempt`` ends at the final response; judging it is the caller's.
"""

import httpx2

from greenrobin_stocks._core import ClientState, Routine, send
from greenrobin_stocks._request.errors import (
    ConnectionFailedError,
    RequestFailedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request.values import FormData, JSONValue, Method, QueryParams

# httpx2's own bound when its client follows redirects, so both paths give up alike.
MAX_HOPS = 20

# First match wins: a timeout is also a transport error.
_FAILURES: tuple[tuple[type[Exception], type[RequestFailedError]], ...] = (
    (httpx2.TimeoutException, RequestTimeoutError),
    (httpx2.TransportError, ConnectionFailedError),
    (httpx2.TooManyRedirects, ConnectionFailedError),
    (httpx2.DecodingError, UnexpectedResponseError),
)
_MAPPED: tuple[type[Exception], ...] = tuple(raised for raised, _ in _FAILURES)


def build_request(  # noqa: PLR0913 -- the request's parts, each a keyword the entries pass through
    state: ClientState,
    method: Method,
    url: str,
    *,
    params: QueryParams | None,
    json: JSONValue | None,
    data: FormData | None,
) -> httpx2.Request:
    """Build one request on the state's httpx2 client.

    The query is the URL's own, then ``params``, each key of ``params`` replacing the
    URL's: passed whole as ``params``, it survives a caller-built client's default
    params, which httpx2 would otherwise put in its place. The package headers go without
    their ``Content-Type``, so httpx2 sets the one matching ``json`` or ``data``.

    Raises:
        ValueError: Both ``json`` and ``data`` are given.
    """
    if json is not None and data is not None:
        msg = "pass the body as json= or as data=, not both: json= and data= were given"
        raise ValueError(msg)
    headers = state.headers()
    headers.pop("Content-Type", None)
    return state.http.build_request(
        method,
        url,
        params=httpx2.URL(url).params.merge(params or {}),
        json=json,
        data=data,
        headers=headers,
    )


def send_following(request: httpx2.Request) -> Routine[httpx2.Response]:
    """Send ``request``, then each redirect the httpx2 client left for its caller to follow.

    httpx2 sets ``next_request`` only when its client doesn't follow redirects itself; that
    request carries httpx2's own method change, body and ``Authorization`` handling.

    Raises:
        httpx2.TooManyRedirects: The response after ``MAX_HOPS`` redirects is one more.
    """
    response = yield from send(request)
    for _ in range(MAX_HOPS):
        if response.next_request is None:
            return response
        response = yield from send(response.next_request)
    if response.next_request is not None:
        msg = f"exceeded the maximum of {MAX_HOPS} redirects"
        raise httpx2.TooManyRedirects(msg, request=response.next_request)
    return response


def attempt(  # noqa: PLR0913 -- the entries' parameters, passed through
    state: ClientState,
    method: Method,
    url: str,
    *,
    params: QueryParams | None,
    json: JSONValue | None,
    data: FormData | None,
    hooked: bool,  # noqa: ARG001 -- Scope 2's session hook reads it
) -> Routine[httpx2.Response]:
    """Send one logical request and return its final response, whatever its status.

    Raises:
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, or too many redirects.
        UnexpectedResponseError: httpx2 couldn't decode the answer's content encoding.
    """
    request = build_request(state, method, url, params=params, json=json, data=data)
    failure: type[RequestFailedError] = RequestFailedError
    detail = ""
    try:
        return (yield from send_following(request))
    except _MAPPED as exc:
        failure = next(kind for raised, kind in _FAILURES if isinstance(exc, raised))
        detail = type(exc).__name__
    # Raised here, after the handler, so it chains neither httpx2's exception nor its
    # request, whose headers hold the Authorization.
    raise failure(method=method, url=url, detail=detail)
