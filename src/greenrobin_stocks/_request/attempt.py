"""One logical request: the session hook, the sends, the 401 resend and the 429/503 retry.

Each pass of ``attempt`` calls the hook, builds the request anew from the same inputs and
sends it with ``send_attempt``, the only caller of ``send_following``. ``build_request`` is
the only place a request is built. ``attempt`` ends at the final response; judging it is the
caller's.

Records go to this module's logger, ``greenrobin_stocks._request.attempt``: one DEBUG per
send with the method, the redacted URL the routine asked for and the final status or the
failure's kind (``SENT``, ``SEND_FAILED``), and one INFO before each resend: the 401 resend
(``RESENDING``) and each 429/503 retry (``RETRYING``). Redirect hops, hook calls and
exceptions the path lets through get none, and nothing is logged above INFO: failures raise.
"""

import logging
from collections.abc import Mapping

import httpx2

from greenrobin_stocks._core import ClientState, Routine, wait
from greenrobin_stocks._request.errors import (
    ConnectionFailedError,
    RequestFailedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    mark_unsent,
)
from greenrobin_stocks._request.judge import response_body
from greenrobin_stocks._request.recordfilter import send_gated
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._request.retry import retry_after_seconds, retry_wait
from greenrobin_stocks._request.settings import RequestSettings, request_timeout
from greenrobin_stocks._request.useragent import USER_AGENT
from greenrobin_stocks._request.values import FormData, JSONValue, Method, QueryParams

logger = logging.getLogger(__name__)

SENT = "Sent %s %s: status %d"
SEND_FAILED = "Sent %s %s: %s"
RESENDING = "Sending %s %s once more after the session hook"
RETRYING = "Retrying %s %s after status %d: waiting %g s before send %d"

# httpx2's own bound when its client follows redirects, so both paths give up alike.
MAX_HOPS = 20

UNAUTHORIZED = 401
RETRY_STATUSES = frozenset({429, 503})

# The headers a request's own ``headers`` may not set, lower-cased: the client's login and
# the library's identity.
_PROTECTED_HEADERS = frozenset({"authorization", "user-agent"})

# First match wins: a timeout is also a transport error.
_FAILURES: tuple[tuple[type[Exception], type[RequestFailedError]], ...] = (
    (httpx2.TimeoutException, RequestTimeoutError),
    (httpx2.TransportError, ConnectionFailedError),
    (httpx2.TooManyRedirects, ConnectionFailedError),
    (httpx2.DecodingError, UnexpectedResponseError),
)
_MAPPED: tuple[type[Exception], ...] = tuple(raised for raised, _ in _FAILURES)
# The failures httpx2 raises before a connection is made, so no byte of the request was sent.
_BEFORE_CONNECTION: tuple[type[httpx2.RequestError], ...] = (
    httpx2.ConnectError,
    httpx2.ConnectTimeout,
    httpx2.PoolTimeout,
)


def build_request(  # noqa: PLR0913 -- the request's parts, each a keyword the entries pass through
    state: ClientState,
    method: Method,
    url: str,
    *,
    params: QueryParams | None,
    json: JSONValue | None,
    data: FormData | None,
    headers: Mapping[str, str] | None = None,
) -> httpx2.Request:
    """Build one request on the state's httpx2 client.

    The query is the URL's own, then ``params``, each key of ``params`` replacing the
    URL's: passed whole as ``params``, it survives a caller-built client's default
    params, which httpx2 would otherwise put in its place. The package headers go without
    their ``Content-Type``, so httpx2 sets the one matching ``json`` or ``data``, then with
    ``headers`` over them, then with the library's ``User-Agent``, which replaces the httpx2
    client's own. The request carries its bound (``request_timeout``), so a redirect hop
    keeps it.

    Args:
        state: The client's state.
        method: The HTTP method.
        url: The URL; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON.
        data: A body sent as a form; not with ``json``.
        headers: This request's own headers, each replacing a package header of that name;
            not ``Authorization`` or ``User-Agent``, in any letter case.

    Raises:
        ValueError: ``headers`` names ``Authorization`` or ``User-Agent``.
    """
    own = headers or {}
    if refused := [name for name in own if name.lower() in _PROTECTED_HEADERS]:
        # Names only: a value may be a token.
        msg = f"a request's headers= may not set {', '.join(refused)}"
        raise ValueError(msg)
    sent = state.headers()
    sent.pop("Content-Type", None)
    sent.update(own)
    sent["User-Agent"] = USER_AGENT
    return state.http.build_request(
        method,
        url,
        params=httpx2.URL(url).params.merge(params or {}),
        json=json,
        data=data,
        headers=sent,
        timeout=request_timeout(state.get(RequestSettings), state.http),
    )


def send_following(request: httpx2.Request) -> Routine[httpx2.Response]:
    """Send ``request``, then each redirect the httpx2 client left for its caller to follow.

    httpx2 sets ``next_request`` only when its client doesn't follow redirects itself; that
    request carries httpx2's own method change, body and ``Authorization`` handling.

    Raises:
        httpx2.TooManyRedirects: The response after ``MAX_HOPS`` redirects is one more.
    """
    response = yield from send_gated(request)
    for _ in range(MAX_HOPS):
        if response.next_request is None:
            return response
        response = yield from send_gated(response.next_request)
    if response.next_request is not None:
        msg = f"exceeded the maximum of {MAX_HOPS} redirects"
        raise httpx2.TooManyRedirects(msg, request=response.next_request)
    return response


def send_attempt(request: httpx2.Request, *, method: str, url: str) -> Routine[httpx2.Response]:
    """Send one built request, following its redirects, map a transport failure, and log it.

    Each call emits one DEBUG record: ``SENT`` with the final status, or ``SEND_FAILED``
    with the mapped failure's kind, such as "timed out". A failure before the connection
    to ``request`` itself was made, not to a redirect hop, is marked ``unsent``.

    Args:
        request: The request this pass built.
        method: The request's method, for the message.
        url: The URL the routine asked for, for the message.

    Returns:
        The final response, whatever its status.

    Raises:
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, or too many redirects.
        UnexpectedResponseError: httpx2 couldn't decode the answer's content encoding.
    """
    try:
        response = yield from send_following(request)
    except _MAPPED as exc:
        failure = next(kind for raised, kind in _FAILURES if isinstance(exc, raised))
        detail = type(exc).__name__
        # httpx2 sets the failed request on the exception; a redirect hop's is another one.
        before_connection = isinstance(exc, _BEFORE_CONNECTION) and exc.request is request
    else:
        logger.debug(SENT, method, redacted_url(url), response.status_code)
        return response
    # The kind phrase the exception's message starts with, so the two can't drift. Read
    # private: a public attribute would add to the exported exceptions' API.
    kind = failure._phrase.lower()  # pyright: ignore[reportPrivateUsage]
    logger.debug(SEND_FAILED, method, redacted_url(url), kind)
    error = failure(method=method, url=url, detail=detail)
    if before_connection:
        mark_unsent(error)
    # Raised here, after the handler, so it chains neither httpx2's exception nor its
    # request, whose headers hold the Authorization.
    raise error


def attempt(  # noqa: PLR0913 -- the entries' parameters, passed through
    state: ClientState,
    method: Method,
    url: str,
    *,
    params: QueryParams | None,
    json: JSONValue | None,
    data: FormData | None,
    hooked: bool,
    headers: Mapping[str, str] | None = None,
) -> Routine[httpx2.Response]:
    """Send one logical request and return its final response, unless a 429 or 503 is left.

    A hooked request calls the client's session hook (read once, at the start) before each
    send. A 401 to a hooked request gets the hook's 401 call and is sent once more; a GET
    answered 429 or 503 waits and is sent again within the retry limits. The resend and the
    retries count apart, and no other answer or failure is sent again. Each send is built
    from the same parts, ``headers`` included.

    Args:
        state: The client's state.
        method: The HTTP method.
        url: The URL; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON.
        data: A body sent as a form; not with ``json``.
        hooked: Whether the session hook runs around this request.
        headers: This request's own headers, as ``build_request`` takes them.

    Raises:
        ValueError: Both ``json`` and ``data`` are given; neither the hook nor a send runs.
            Or ``headers`` names ``Authorization`` or ``User-Agent``, as ``build_request``
            raises it, before the first send.
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, or too many redirects.
        UnexpectedResponseError: httpx2 couldn't decode the answer's content encoding.
        httpx2.InvalidURL: ``url`` with ``params`` can't be built into a URL; nothing is sent.
    """
    if json is not None and data is not None:
        msg = "pass the body as json= or as data=, not both: json= and data= were given"
        raise ValueError(msg)
    settings = state.get(RequestSettings)
    hook = settings.session_hook if hooked else None
    retries, waited, resent, sends = 0, 0.0, False, 0
    while True:
        # The hook's calls stay outside every handler, so its exceptions pass unchained.
        if hook is not None:
            yield from hook.before_request(state)
        sent = build_request(
            state, method, url, params=params, json=json, data=data, headers=headers
        )
        response = yield from send_attempt(sent, method=method, url=url)
        sends += 1
        if response.status_code == UNAUTHORIZED and hook is not None and not resent:
            yield from hook.after_unauthorized(state, sent)
            resent = True
            logger.info(RESENDING, method, redacted_url(url))
            continue
        if response.status_code not in RETRY_STATUSES:
            return response
        # The first line only: an HTTP date holds a comma, so values aren't split on one.
        asked = retry_after_seconds(
            next(iter(response.headers.get_list("Retry-After")), None), now=state.clock.now()
        )
        pause = retry_wait(
            method=method,
            retries=retries,
            waited=waited,
            asked=asked,
            max_retries=settings.max_retries,
        )
        if pause is None:
            raise RetryLaterError(
                method=method,
                url=url,
                status=response.status_code,
                body=response_body(response),
                retry_after=asked,
            )
        logger.info(RETRYING, method, redacted_url(url), response.status_code, pause, sends + 1)
        if pause > 0:
            yield from wait(pause)
        waited += pause
        retries += 1
