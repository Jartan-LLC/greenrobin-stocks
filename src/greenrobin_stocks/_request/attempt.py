"""One logical request: the session hook, the sends, the 401 resend and the 429/503 retry.

Each pass of ``attempt_with`` calls the hook, builds the request anew from the same inputs
and runs the send step through ``send_attempt``; then the 401 resend (``ResendStep``) and the
429/503 retry (``RetryStep``), each a step of its own with its own state, may ask for one
more pass. ``attempt`` is that loop with
``send_following`` as its step, or ``send_once`` for a signed request; the quote stream's
upgrade gives it a step that opens a WebSocket, whose answer is a connection or a response.
``build_request`` is the only place a request is built, and so the only place a signed request
is signed. ``attempt`` ends at the final response; judging it is the caller's.

An unsigned request's redirects are followed here, hop by hop, whatever the httpx2 client's
own setting, so each hop is checked before it is sent: a hop that would carry a POST, PATCH
or DELETE, with its body, to a URL ``is_robinhood_url`` rejects is the final response, and
nothing is sent to that URL. No hop is sent with the httpx2 client's own ``auth``.

With ``signed=`` (a ``SignedMode``) a request is sent in the signed mode, which ``signing.py``
states.

Once the client's close has begun (its state's closed mark), every pass is refused with
``ConnectionFailedError`` holding ``CLIENT_CLOSED``, before its hook and again just before its
send, so nothing is sent; httpx2's own refusal to send on a closed httpx2 client, met by a
send that got past those checks as another thread closed the client, raises the same.

Records go to this module's logger, ``greenrobin_stocks._request.attempt``: one DEBUG per
send with the method, the redacted URL the routine asked for and the final status or the
failure's kind (``SENT``, ``SEND_FAILED``), and one INFO before each resend: the 401 resend
(``RESENDING``) and each 429/503 retry (``RETRYING``). Redirect hops, hook calls and
exceptions the path lets through get none, and nothing is logged above INFO: failures raise.
"""

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Final, TypeVar, cast

import httpx2

from greenrobin_stocks._core import (
    REPORT_BUG,
    SWITCHING_PROTOCOLS,
    ClientState,
    Effect,
    OpenEffect,
    Routine,
    SendEffect,
    wait,
)
from greenrobin_stocks._request.errors import (
    ConnectionFailedError,
    RequestFailedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    mark_unsent,
)
from greenrobin_stocks._request.hooks import NO_SESSION_HOOK, SessionHook
from greenrobin_stocks._request.hosts import is_robinhood_url
from greenrobin_stocks._request.judge import response_body
from greenrobin_stocks._request.recordfilter import send_gated
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._request.retry import retry_after_seconds, retry_wait
from greenrobin_stocks._request.settings import RequestSettings, request_timeout
from greenrobin_stocks._request.signing import SignedMode, SigningInput
from greenrobin_stocks._request.useragent import USER_AGENT
from greenrobin_stocks._request.values import FormData, JSONValue, Method, QueryParams

logger = logging.getLogger(__name__)

_A = TypeVar("_A")

SENT = "Sent %s %s: status %d"
SEND_FAILED = "Sent %s %s: %s"
RESENDING = "Sending %s %s once more after the session hook"
RETRYING = "Retrying %s %s after status %d: waiting %g s before send %d"

# The closed client's refusal, of a request, an upgrade or a handshake the close stopped.
CLIENT_CLOSED: Final = "the client was closed"

# The hops followed for a client that leaves redirects to its caller: httpx2's default
# ``max_redirects``, so both kinds of client give up alike.
MAX_HOPS = 20

# The methods a redirect hop may carry only to a Robinhood URL. The hop's method is enough:
# httpx2 keeps the body exactly when it keeps the method, which it does on a 307 or 308 and on
# a 301 to anything but a POST.
_BODY_METHODS = frozenset({"POST", "PATCH", "DELETE"})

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
# What failed, in words, ending the message; first match wins. Apart from ``_FAILURES`` because
# the kind keys on broad classes and the words on fine ones: one table would repeat the kind on
# each fine row.
_FAILURE_WORDS: tuple[tuple[type[Exception], str], ...] = (
    (httpx2.ConnectTimeout, "the connection wasn't made within the timeout"),
    (httpx2.WriteTimeout, "the request wasn't sent within the timeout"),
    (httpx2.ReadTimeout, "no answer came within the timeout"),
    (httpx2.PoolTimeout, "no connection came free within the timeout"),
    (httpx2.TimeoutException, "a wait ran past the timeout"),
    (httpx2.ConnectError, "the connection couldn't be made"),
    (httpx2.WriteError, "the connection broke while sending the request"),
    (httpx2.ReadError, "the connection broke while reading the answer"),
    (httpx2.CloseError, "the connection broke while closing"),
    (httpx2.NetworkError, "the connection broke"),
    (
        httpx2.RemoteProtocolError,
        "the server broke HTTP or closed the connection without an answer",
    ),
    (httpx2.LocalProtocolError, "the request broke HTTP"),
    (httpx2.ProtocolError, "the exchange broke HTTP"),
    (httpx2.ProxyError, "the proxy failed"),
    (httpx2.UnsupportedProtocol, "the URL's scheme isn't supported"),
    (httpx2.TransportError, "the transport failed"),
    (httpx2.TooManyRedirects, "too many redirects"),
    (httpx2.DecodingError, "the answer's content encoding can't be decoded"),
)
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
    signed: SignedMode | None = None,
    authorized: bool = True,
) -> httpx2.Request:
    """Build one request on the state's httpx2 client, and sign it when ``signed`` is given.

    The query is the URL's own with each key of ``params`` replacing it, passed whole as
    ``params`` so a caller-built client's default params can't take its place. The headers
    are the package's without ``Content-Type``, so httpx2 sets the one matching the body,
    with ``headers`` over them and the library's ``User-Agent`` over all. The request
    carries its bound (``request_timeout``), so a redirect hop keeps it.

    A signed request carries no ``Authorization`` and no ``Cookie``, whatever the httpx2
    client would add, as ``signing.py`` describes, and gets the mode's signer's headers over
    the others.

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
        signed: The signed mode, whose signer signs the built request; ``None``, the default,
            signs nothing.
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
    if signed is None:
        if not authorized:
            built.headers.pop("Authorization", None)
        return built
    built.headers.pop("Authorization", None)
    built.headers.pop("Cookie", None)
    signing = SigningInput(
        method=built.method,
        path=built.url.raw_path.decode("ascii"),
        body=built.content,
        now=state.clock.now(),
    )
    built.headers.update(signed.signer(signing))
    return built


def send_once(request: httpx2.Request) -> Routine[httpx2.Response]:
    """Send ``request`` once, for the signed mode, whatever the httpx2 client's settings.

    It goes with redirects and the httpx2 client's own ``auth`` off, so a redirect is the
    response and no hop is sent.
    """
    return send_gated(request, follow_redirects=False, client_auth=False)


def send_following(
    request: httpx2.Request,
    *,
    client_follows: bool = False,
    client_max_redirects: int = MAX_HOPS,
) -> Routine[httpx2.Response]:
    """Send ``request``, then follow each redirect here, checking every hop before it is sent.

    Each send goes with redirects off, so httpx2 returns a redirect with ``next_request`` set:
    the hop, carrying httpx2's own method change, body and ``Authorization`` handling. A
    redirect whose hop would carry a POST, PATCH or DELETE, with its body, to a URL
    ``is_robinhood_url`` rejects is returned as the response and its hop isn't sent, so the
    judge refuses it as any redirect left unfollowed. Any other hop is sent as httpx2 sends
    one when it follows redirects itself, whatever the client's ``follow_redirects``: the
    client's own ``auth`` runs for the first send only, and no hop is sent with it, so a hop
    keeps the ``Authorization`` of the send before it for the same origin and carries none to
    another, as httpx2 decides. At most ``client_max_redirects`` hops are sent when the client
    follows redirects itself, ``MAX_HOPS`` otherwise.

    Args:
        request: The request to send.
        client_follows: The httpx2 client's ``follow_redirects``; it sets the hop limit only.
        client_max_redirects: The httpx2 client's ``max_redirects``.

    Raises:
        httpx2.TooManyRedirects: The response after the last hop allowed is one more redirect.
    """
    max_hops = client_max_redirects if client_follows else MAX_HOPS
    response = yield from send_gated(request, follow_redirects=False)
    for _ in range(max_hops):
        hop = response.next_request
        if hop is None or _carries_a_body_off_robinhood(hop):
            return response
        response = yield from send_gated(hop, follow_redirects=False, client_auth=False)
    if response.next_request is not None:
        msg = f"exceeded the maximum of {max_hops} redirects"
        raise httpx2.TooManyRedirects(msg, request=response.next_request)
    return response


def _carries_a_body_off_robinhood(hop: httpx2.Request) -> bool:
    """Say whether ``hop`` would carry a POST, PATCH or DELETE body to a URL off Robinhood."""
    return hop.method in _BODY_METHODS and not is_robinhood_url(hop.url)


def send_attempt(  # noqa: PLR0913 -- the step, its request and the pass it belongs to
    send: Routine[_A],
    *,
    state: ClientState,
    request: httpx2.Request,
    method: str,
    url: str,
    first_pass: bool,
) -> Routine[_A]:
    """Run one send step, map an httpx2 failure, and log it.

    Each call emits one DEBUG record: ``SENT`` with the final status, 101 for an answer
    that isn't a response (a connection the step opened), or ``SEND_FAILED`` with the
    mapped failure's kind, such as "timed out". A failure before the connection to
    ``request`` itself was made, not to a redirect hop, is marked ``unsent``.

    httpx2's ``RuntimeError`` for a send on its closed client, once the client's close has
    begun, is the closed client's refusal: ``ConnectionFailedError`` with ``CLIENT_CLOSED``,
    marked ``unsent`` when it refused ``request`` itself on the logical request's first pass.
    Any other ``RuntimeError`` propagates.

    Args:
        send: The send step, run on ``request``.
        state: The client's state, whose closed mark and httpx2 client tell a closed
            client's refusal apart.
        request: The request this pass built.
        method: The request's method, for the message.
        url: The URL the routine asked for, for the message.
        first_pass: Whether this is the logical request's first pass, before which nothing
            of it was sent.

    Returns:
        The step's answer, whatever its status.

    Raises:
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, too many redirects, or the client
            was closed.
        UnexpectedResponseError: httpx2 couldn't decode the answer's content encoding.
    """
    sends = _Sends()
    try:
        answer = yield from _noting_sends(send, sends)
    except _MAPPED as exc:
        failure = next(kind for raised, kind in _FAILURES if isinstance(exc, raised))
        detail = next(words for raised, words in _FAILURE_WORDS if isinstance(exc, raised))
        # httpx2 sets the failed request on the exception; a redirect hop's is another one.
        before_connection = isinstance(exc, _BEFORE_CONNECTION) and _failed_request(exc) is request
    except RuntimeError:
        if not (state.closed and state.http.is_closed):
            raise
        failure, detail = ConnectionFailedError, CLIENT_CLOSED
        before_connection = first_pass and not sends.answered
    else:
        status = answer.status_code if isinstance(answer, httpx2.Response) else SWITCHING_PROTOCOLS
        logger.debug(SENT, method, redacted_url(url), status)
        return answer
    # The kind phrase the exception's message starts with, so the two can't drift. Read
    # private: a public attribute would add to the exported exceptions' API.
    kind = failure._phrase  # pyright: ignore[reportPrivateUsage]
    logger.debug(SEND_FAILED, method, redacted_url(url), kind)
    error = failure(method=method, url=url, detail=detail)
    if before_connection:
        mark_unsent(error)
    # Raised here, after the handler, so it chains neither httpx2's exception nor its
    # request, whose headers hold the Authorization.
    raise error


@dataclass
class _Sends:
    """Whether a send of one step was answered, so a later failure isn't its first send's."""

    answered: bool = False


def _noting_sends(step: Routine[_A], sends: _Sends) -> Routine[_A]:
    """Run ``step`` as ``yield from`` would, noting in ``sends`` once one of its sends is answered.

    A failure is thrown into ``step`` from outside any handler, as the drivers throw it, so it
    gains no ``__context__``. However this routine ends, closed, or interrupted between the
    driver's answer and the step's resume, it closes ``step``, so the step's own ``finally``
    blocks run (the upgrade's end of its attempt among them).
    """
    answer: object = None
    failure: BaseException | None = None
    # The loop's head is a call, not a ``try``: CPython leaves the opcode of a ``try`` line a
    # loop jumps back to outside the enclosing ``finally``'s range, so an interrupt landing
    # there would skip the step's close.
    try:
        while True:
            ended, effect = _resumed(step, answer, failure)
            if ended:
                return cast("_A", effect)
            answer, failure = None, None
            try:
                answer = yield cast("Effect", effect)
            except GeneratorExit:
                raise
            except BaseException as exc:
                failure = exc
            else:
                sends.answered = sends.answered or isinstance(effect, SendEffect | OpenEffect)
    finally:
        step.close()


def _resumed(
    step: Routine[_A], answer: object, failure: BaseException | None
) -> tuple[bool, object]:
    """Resume ``step`` with ``answer``, or throw ``failure`` in: its next effect, or its result.

    Returns:
        ``(False, effect)`` while the step runs, ``(True, result)`` once it has returned.
    """
    try:
        effect = step.send(answer) if failure is None else step.throw(failure)
    except StopIteration as stop:
        return True, stop.value
    return False, effect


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
    signed: SignedMode | None = None,
    authorized: bool = True,
) -> Routine[httpx2.Response]:
    """Send one logical request and return its final response, unless a 429 or 503 is left.

    A hooked request calls the client's session hook (read once, at the start) before each
    send, unless that hook is ``NO_SESSION_HOOK`` (no login in place): then no hook runs and
    a 401 is final, as for an unhooked request. A 401 to a hooked request whose client holds
    another hook gets the hook's 401 call and is sent once more; a GET
    answered 429 or 503 is sent again as the clients' ``max_retries`` entry states. The
    resend and the retries count apart, and no other answer or failure is sent again. Each
    send is built from the same parts, ``headers`` included.

    An unsigned request's redirects are followed by ``send_following``, which reads the
    httpx2 client's redirect settings once, at the start: a redirect that would carry a POST,
    PATCH or DELETE, with its body, to a URL ``is_robinhood_url`` rejects is the final
    response, which the caller's judge refuses, and nothing is sent to that URL.

    A signed request (``signed`` given) calls no hook, whatever ``hooked`` says, so a 401 is
    final; it is signed anew for each send, and sent by ``send_once``, so a redirect is final
    too and no hop is sent.

    Once the client's close has begun, every pass is refused before it is sent, as
    ``attempt_with`` says.

    Args:
        state: The client's state.
        method: The HTTP method.
        url: The URL; its own query is kept.
        params: Query parameters, each replacing a key of the URL's own query.
        json: A body sent as JSON.
        data: A body sent as a form; not with ``json``.
        hooked: Whether the session hook runs around this request.
        headers: This request's own headers, as ``build_request`` takes them.
        signed: The signed mode, as ``build_request`` takes it; ``None`` for an unsigned
            request.
        authorized: Whether the request carries ``Authorization``, as ``build_request`` takes it.

    Raises:
        ValueError: Both ``json`` and ``data`` are given, ``headers`` names ``Authorization``
            or ``User-Agent`` in any letter case, or ``authorized`` is False on a hooked
            unsigned request; neither the hook nor a send runs.
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport error, too many redirects, or the client
            was closed, as ``attempt_with`` raises it.
        UnexpectedResponseError: httpx2 couldn't decode the answer's content encoding.
        httpx2.InvalidURL: ``url`` with ``params`` can't be built into a URL; nothing is sent.
    """
    if json is not None and data is not None:
        msg = f"pass the body as json= or as data=, not both: json= and data= were given; {REPORT_BUG}"
        raise ValueError(msg)
    if refused := [name for name in headers or {} if name.lower() in _PROTECTED_HEADERS]:
        # Names only: a value may be a token.
        msg = f"a request's headers= may not set {', '.join(refused)}; {REPORT_BUG}"
        raise ValueError(msg)
    if not authorized and hooked and signed is None:
        # The hook's 401 call matches the refused request to the session by its Authorization.
        msg = f"a request sent with authorized=False needs hooked=False; {REPORT_BUG}"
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
            signed=signed,
            authorized=authorized,
        )

    client_follows, client_max_redirects = state.http.follow_redirects, state.http.max_redirects

    def send(request: httpx2.Request) -> Routine[httpx2.Response]:
        if signed is not None:
            return send_once(request)
        return send_following(
            request, client_follows=client_follows, client_max_redirects=client_max_redirects
        )

    return (
        yield from attempt_with(
            state, method, url, hooked=hooked and signed is None, build=build, send=send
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
    connection the step opened, is returned at once. A response goes to the resend step,
    then to the retry step, as ``attempt`` says; either may ask for one more pass, and a
    response neither takes is returned.

    Once the client's close has begun, a pass is refused with ``ConnectionFailedError``
    holding ``CLIENT_CLOSED``: checked before the hook, so a closed client runs no hook, and
    again after the build, with no effect between that check and the send's. The refusal is
    marked ``unsent`` on the logical request's first pass, before which nothing was sent; a
    refused resend or retry isn't. It is never sent again, and gets no record.

    Args:
        state: The client's state.
        method: The HTTP method, for the retry policy and the records.
        url: The URL the routine asked for, for the records and the failures.
        hooked: Whether the session hook runs around this request; none runs while the
            client holds ``NO_SESSION_HOOK``.
        build: Builds the request for one pass.
        send: Sends one built request.

    Raises:
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        ConnectionFailedError: The client was closed; nothing of this pass was sent.
        RequestFailedError: As ``send_attempt`` raises it.
    """
    settings = state.get(RequestSettings)
    installed = settings.session_hook
    hook = installed if hooked and installed is not NO_SESSION_HOOK else None
    resend = ResendStep(hook)
    retry = RetryStep(settings.max_retries)
    sends = 0
    while True:
        _refuse_if_closed(state, method, url, first_pass=sends == 0)
        # The hook's calls stay outside every handler, so its exceptions pass unchained.
        if hook is not None:
            yield from hook.before_request(state)
        sent = build()
        _refuse_if_closed(state, method, url, first_pass=sends == 0)
        answer = yield from send_attempt(
            send(sent), state=state, request=sent, method=method, url=url, first_pass=sends == 0
        )
        sends += 1
        if not isinstance(answer, httpx2.Response):
            return answer
        if (yield from resend(state, answer, sent, method=method, url=url)):
            continue
        if (yield from retry(state, answer, method=method, url=url, next_send=sends + 1)):
            continue
        return answer


def _refuse_if_closed(state: ClientState, method: Method, url: str, *, first_pass: bool) -> None:
    """Raise the closed client's refusal once its close has begun; ``unsent`` on the first pass."""
    if not state.closed:
        return
    error = ConnectionFailedError(method=method, url=url, detail=CLIENT_CLOSED)
    if first_pass:
        mark_unsent(error)
    raise error


@dataclass
class ResendStep:
    """The 401 resend of one logical request: once, after the session hook's 401 call.

    Attributes:
        hook: The session hook of a hooked request; ``None`` for an unhooked one, or one
            whose client holds ``NO_SESSION_HOOK``, whose 401 is final.
        used: Whether this logical request has had its resend.
    """

    hook: SessionHook | None
    used: bool = field(default=False, init=False)

    def __call__(
        self,
        state: ClientState,
        answer: httpx2.Response,
        sent: httpx2.Request,
        *,
        method: Method,
        url: str,
    ) -> Routine[bool]:
        """Say whether ``answer`` is sent once more, calling the hook's 401 call when it is.

        A 401 to a hooked request that hasn't had its resend gets ``after_unauthorized``
        with the refused request, then the ``RESENDING`` record. Any other answer gets no
        call and no record.

        Args:
            state: The client's state.
            answer: The response to this pass's send.
            sent: The request this pass built, as the hook's 401 call takes it.
            method: The HTTP method, for the record.
            url: The URL the routine asked for, for the record.

        Returns:
            ``True`` to send once more, ``False`` otherwise.
        """
        if answer.status_code != UNAUTHORIZED or self.hook is None or self.used:
            return False
        # Called outside any handler, so its exceptions pass unchained.
        yield from self.hook.after_unauthorized(state, sent)
        self.used = True
        logger.info(RESENDING, method, redacted_url(url))
        return True


@dataclass
class RetryStep:
    """The 429/503 retries of one logical request, within the client's retry budget.

    The budget is per logical request: the 401 resend doesn't reset it.

    Attributes:
        max_retries: The client's retry limit.
        retries: The retries this logical request has used.
        waited: The seconds it has waited before them.
    """

    max_retries: int
    retries: int = field(default=0, init=False)
    waited: float = field(default=0.0, init=False)

    def __call__(
        self,
        state: ClientState,
        answer: httpx2.Response,
        *,
        method: Method,
        url: str,
        next_send: int,
    ) -> Routine[bool]:
        """Say whether ``answer`` is sent again, waiting first when it is.

        A 429 or 503 is retried after the wait ``retry_wait`` gives for ``Retry-After``'s
        first line, logged first as ``RETRYING`` with ``next_send``; with no wait left in
        the budget it raises. Any other answer gets no record and no wait.

        Args:
            state: The client's state, whose clock reads ``Retry-After`` and waits.
            answer: The response to this pass's send.
            method: The HTTP method, for the retry policy and the record.
            url: The URL the routine asked for, for the record and the failure.
            next_send: The number the next send would have in this logical request.

        Returns:
            ``True`` to send again, ``False`` otherwise.

        Raises:
            RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        """
        if answer.status_code not in RETRY_STATUSES:
            return False
        # The first line only: an HTTP date holds a comma, so values aren't split on one.
        asked = retry_after_seconds(
            next(iter(answer.headers.get_list("Retry-After")), None), now=state.clock.now()
        )
        pause = retry_wait(
            method=method,
            retries=self.retries,
            waited=self.waited,
            asked=asked,
            max_retries=self.max_retries,
        )
        if pause is None:
            raise RetryLaterError(
                method=method,
                url=url,
                status=answer.status_code,
                body=response_body(answer),
                retry_after=asked,
            )
        logger.info(RETRYING, method, redacted_url(url), answer.status_code, pause, next_send)
        if pause > 0:
            yield from wait(pause)
        self.waited += pause
        self.retries += 1
        return True
