"""One logical request: the session hook, the sends, the 401 resend and the 429/503 retry.

Each pass of ``attempt_with`` calls the hook, builds the request anew from the same inputs
and runs the send step through ``send_attempt``. ``attempt`` is that loop with
``send_following`` as its step; the quote stream's upgrade gives it a step that opens a
WebSocket, whose answer is a connection or a response. ``build_request`` is the only place a
request is built, and so the only place a signed request is signed. ``attempt`` ends at the
final response; judging it is the caller's.

With ``signer=`` a request is sent in the signed mode, which ``signing.py`` states.

Records go to this module's logger, ``greenrobin_stocks._request.attempt``: one DEBUG per
send with the method, the redacted URL the routine asked for and the final status or the
failure's kind (``SENT``, ``SEND_FAILED``), and one INFO before each resend: the 401 resend
(``RESENDING``) and each 429/503 retry (``RETRYING``). Redirect hops, hook calls and
exceptions the path lets through get none, and nothing is logged above INFO: failures raise.
"""

import logging
from collections.abc import Callable, Mapping
from typing import TypeVar

import httpx2

from greenrobin_stocks._core import SWITCHING_PROTOCOLS, ClientState, Routine, wait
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
from greenrobin_stocks._request.signing import Signer, SigningInput
from greenrobin_stocks._request.useragent import USER_AGENT
from greenrobin_stocks._request.values import FormData, JSONValue, Method, QueryParams

logger = logging.getLogger(__name__)

_A = TypeVar("_A")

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
    signer: Signer | None = None,
    authorized: bool = True,
) -> httpx2.Request:
    """Build one request on the state's httpx2 client, and sign it when ``signer`` is given.

    The query is the URL's own with each key of ``params`` replacing it, passed whole as
    ``params`` so a caller-built client's default params can't take its place. The headers
    are the package's without ``Content-Type``, so httpx2 sets the one matching the body,
    with ``headers`` over them and the library's ``User-Agent`` over all. The request
    carries its bound (``request_timeout``), so a redirect hop keeps it.

    A signed request carries no ``Authorization`` and no ``Cookie``, whatever the httpx2
    client would add, as ``signing.py`` describes, and gets the signer's headers over the
    others.

    Args:
        state: The client's state.
        method: The HTTP method.
        url: The URL; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON.
        data: A body sent as a form; not with ``json``.
        headers: This request's own headers, each replacing a package header of that name;
            not ``Authorization`` or ``User-Agent``, in any letter case, which ``attempt``
            refuses.
        signer: Signs the built request, for the signed mode; ``None``, the default, signs
            nothing.
        authorized: Whether the request carries ``Authorization``, as ``request`` takes it.
    """
    sent = state.headers()
    sent.pop("Content-Type", None)
    sent.update(headers or {})
    sent["User-Agent"] = USER_AGENT
    built = state.http.build_request(
        method,
        url,
        params=httpx2.URL(url).params.merge(params or {}),
        json=json,
        data=data,
        headers=sent,
        timeout=request_timeout(state.get(RequestSettings), state.http),
    )
    if not authorized or signer is not None:
        built.headers.pop("Authorization", None)
    if signer is not None:
        built.headers.pop("Cookie", None)
        signing = SigningInput(
            method=built.method,
            path=built.url.raw_path.decode("ascii"),
            body=built.content,
            now=state.clock.now(),
        )
        built.headers.update(signer(signing))
    return built


def send_following(request: httpx2.Request, *, signed: bool = False) -> Routine[httpx2.Response]:
    """Send ``request``, then each redirect the httpx2 client left for its caller to follow.

    httpx2 sets ``next_request`` only when its client doesn't follow redirects itself; that
    request carries httpx2's own method change, body and ``Authorization`` handling.

    With ``signed=True`` the request is sent once, with redirects and the httpx2 client's own
    ``auth`` off whatever the client's settings, so a redirect is the response and no hop is
    sent.

    Raises:
        httpx2.TooManyRedirects: The response after ``MAX_HOPS`` redirects is one more.
    """
    if signed:
        return (yield from send_gated(request, follow_redirects=False, client_auth=False))
    response = yield from send_gated(request)
    for _ in range(MAX_HOPS):
        if response.next_request is None:
            return response
        response = yield from send_gated(response.next_request)
    if response.next_request is not None:
        msg = f"exceeded the maximum of {MAX_HOPS} redirects"
        raise httpx2.TooManyRedirects(msg, request=response.next_request)
    return response


def send_attempt(
    send: Routine[_A], *, request: httpx2.Request, method: str, url: str
) -> Routine[_A]:
    """Run one send step, map an httpx2 failure, and log it.

    Each call emits one DEBUG record: ``SENT`` with the final status, 101 for an answer
    that isn't a response (a connection the step opened), or ``SEND_FAILED`` with the
    mapped failure's kind, such as "timed out". A failure before the connection to
    ``request`` itself was made, not to a redirect hop, is marked ``unsent``.

    Args:
        send: The send step, run on ``request``.
        request: The request this pass built.
        method: The request's method, for the message.
        url: The URL the routine asked for, for the message.

    Returns:
        The step's answer, whatever its status.

    Raises:
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, or too many redirects.
        UnexpectedResponseError: httpx2 couldn't decode the answer's content encoding.
    """
    try:
        answer = yield from send
    except _MAPPED as exc:
        failure = next(kind for raised, kind in _FAILURES if isinstance(exc, raised))
        detail = type(exc).__name__
        # httpx2 sets the failed request on the exception; a redirect hop's is another one.
        before_connection = isinstance(exc, _BEFORE_CONNECTION) and _failed_request(exc) is request
    else:
        status = answer.status_code if isinstance(answer, httpx2.Response) else SWITCHING_PROTOCOLS
        logger.debug(SENT, method, redacted_url(url), status)
        return answer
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


def _failed_request(exc: httpx2.RequestError) -> httpx2.Request | None:
    """Return the request httpx2 set on ``exc``, or ``None`` when it set none.

    httpx2 sets the request only on a failure inside its transport call. One raised from an
    event hook or an auth flow, which may run after the send, has none, and ``send_attempt``
    doesn't mark it unsent.
    """
    try:
        return exc.request
    except RuntimeError:  # httpx2's answer when no request was set on the exception
        return None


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
    signer: Signer | None = None,
    authorized: bool = True,
) -> Routine[httpx2.Response]:
    """Send one logical request and return its final response, unless a 429 or 503 is left.

    A hooked request calls the client's session hook (read once, at the start) before each
    send. A 401 to a hooked request gets the hook's 401 call and is sent once more; a GET
    answered 429 or 503 waits and is sent again within the retry limits. The resend and the
    retries count apart, and no other answer or failure is sent again. Each send is built
    from the same parts, ``headers`` included.

    A signed request (``signer`` given) calls no hook, whatever ``hooked`` says, so a 401 is
    final; it is signed anew for each send, and sent with redirects and the httpx2 client's
    own ``auth`` off, so a redirect is final too and no hop is sent.

    Args:
        state: The client's state.
        method: The HTTP method.
        url: The URL; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON.
        data: A body sent as a form; not with ``json``.
        hooked: Whether the session hook runs around this request.
        headers: This request's own headers, as ``build_request`` takes them.
        signer: Signs each send, as ``build_request`` takes it; ``None`` for an unsigned
            request.
        authorized: Whether the request carries ``Authorization``, as ``build_request`` takes it.

    Raises:
        ValueError: Both ``json`` and ``data`` are given, ``headers`` names ``Authorization``
            or ``User-Agent`` in any letter case, or ``authorized`` is False on a hooked
            request without ``signer``; neither the hook nor a send runs.
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, or too many redirects.
        UnexpectedResponseError: httpx2 couldn't decode the answer's content encoding.
        httpx2.InvalidURL: ``url`` with ``params`` can't be built into a URL; nothing is sent.
    """
    if json is not None and data is not None:
        msg = "pass the body as json= or as data=, not both: json= and data= were given"
        raise ValueError(msg)
    if refused := [name for name in headers or {} if name.lower() in _PROTECTED_HEADERS]:
        # Names only: a value may be a token.
        msg = f"a request's headers= may not set {', '.join(refused)}"
        raise ValueError(msg)
    if not authorized and hooked and signer is None:
        # The hook's 401 call matches the refused request to the session by its Authorization.
        msg = "a request sent with authorized=False needs hooked=False"
        raise ValueError(msg)

    def build() -> httpx2.Request:
        return build_request(
            state,
            method,
            url,
            params=params,
            json=json,
            data=data,
            headers=headers,
            signer=signer,
            authorized=authorized,
        )

    def send(request: httpx2.Request) -> Routine[httpx2.Response]:
        return send_following(request, signed=signer is not None)

    return (
        yield from attempt_with(
            state, method, url, hooked=hooked and signer is None, build=build, send=send
        )
    )


def attempt_with(  # noqa: PLR0913 -- attempt's policy, with the request's build and send steps
    state: ClientState,
    method: Method,
    url: str,
    *,
    hooked: bool,
    build: Callable[[], httpx2.Request],
    send: Callable[[httpx2.Request], Routine[_A]],
) -> Routine[_A]:
    """Run ``attempt``'s policy around a send step: the hook, the 401 resend, the retries.

    Each pass calls the hook, builds the request with ``build`` and runs ``send`` on it
    through ``send_attempt``. An answer that isn't an ``httpx2.Response``, such as a
    connection the step opened, is returned at once; a response is resent or retried as
    ``attempt`` says.

    Args:
        state: The client's state.
        method: The HTTP method, for the retry policy and the records.
        url: The URL the routine asked for, for the records and the failures.
        hooked: Whether the session hook runs around this request.
        build: Builds the request for one pass.
        send: Sends one built request.

    Raises:
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        RequestFailedError: As ``send_attempt`` raises it.
    """
    settings = state.get(RequestSettings)
    hook = settings.session_hook if hooked else None
    retries, waited, resent, sends = 0, 0.0, False, 0
    while True:
        # The hook's calls stay outside every handler, so its exceptions pass unchained.
        if hook is not None:
            yield from hook.before_request(state)
        sent = build()
        answer = yield from send_attempt(send(sent), request=sent, method=method, url=url)
        sends += 1
        if not isinstance(answer, httpx2.Response):
            return answer
        if answer.status_code == UNAUTHORIZED and hook is not None and not resent:
            yield from hook.after_unauthorized(state, sent)
            resent = True
            logger.info(RESENDING, method, redacted_url(url))
            continue
        if answer.status_code not in RETRY_STATUSES:
            return answer
        # The first line only: an HTTP date holds a comma, so values aren't split on one.
        asked = retry_after_seconds(
            next(iter(answer.headers.get_list("Retry-After")), None), now=state.clock.now()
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
                status=answer.status_code,
                body=response_body(answer),
                retry_after=asked,
            )
        logger.info(RETRYING, method, redacted_url(url), answer.status_code, pause, sends + 1)
        if pause > 0:
            yield from wait(pause)
        waited += pause
        retries += 1
