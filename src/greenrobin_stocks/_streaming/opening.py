"""Opening a quote subscription: the checks, the lookup, the token read, the upgrade, the handshake.

``open_subscription`` runs SD-3's steps in order and returns the open ``Subscription``,
once the one ``FEED_SUBSCRIPTION`` is sent; no reply to it is awaited. Nothing is sent for
a bad or empty set, and nothing is opened for an unknown symbol.

``upgrade`` applies the request path's policy to ``open_connection``, as
``_request.attempt.attempt`` applies it to a send: per pass the session hook, the request
built by ``build_request`` (package headers, the library's ``User-Agent``, the client's
bound), then on a 401 the hook's 401 call and one more pass, on a 429 or 503 the GET retry
policy, and the request path's failure classes for any other answer or failure. Its records
are the request path's: one DEBUG per upgrade with the redacted URL and the status or the
failure's kind, one INFO before a resend or a retry. Nothing here logs a token, a header or
a message body.

From the upgrade on, every failure closes the connection before it is raised.
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, TypeVar, cast

import httpx2
from httpx2.websockets import WebSocketNetworkError

from greenrobin_stocks._core import (
    ClientState,
    Connection,
    Quiet,
    Routine,
    close_connection,
    open_connection,
    receive_message,
    send_message,
    wait,
)
from greenrobin_stocks._market_data import (
    IncompleteResponseError,
    UnknownSymbol,
    instrument_refs_for_symbols,
    normalize_symbols,
)
from greenrobin_stocks._request import (
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestSettings,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    request,
)
from greenrobin_stocks._request.attempt import (
    RESENDING,
    RETRY_STATUSES,
    RETRYING,
    SEND_FAILED,
    SENT,
    UNAUTHORIZED,
    build_request,
)
from greenrobin_stocks._request.judge import response_body
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._request.retry import retry_after_seconds, retry_wait
from greenrobin_stocks._request.settings import request_timeout
from greenrobin_stocks._streaming import protocol
from greenrobin_stocks._streaming.errors import UnknownQuoteSymbolsError
from greenrobin_stocks._streaming.protocol import Kind

logger = logging.getLogger(__name__)

_T = TypeVar("_T")

EMPTY_SET: Final = "stream_quotes needs at least one symbol; the set is empty"
NOT_SWITCHED: Final = "the server didn't switch to a WebSocket"
NO_HANDSHAKE: Final = "the stream didn't open within the read bound"
SWITCHING_PROTOCOLS: Final = 101

# First match wins: a timeout is also a transport error.
_FAILURES: tuple[tuple[type[Exception], type[RequestFailedError]], ...] = (
    (httpx2.TimeoutException, RequestTimeoutError),
    (httpx2.TransportError, ConnectionFailedError),
)
_MAPPED: tuple[type[Exception], ...] = tuple(raised for raised, _ in _FAILURES)


@dataclass(frozen=True)
class Subscription:
    """An open subscription, as the opening hands it to a stream.

    Attributes:
        connection: The open connection.
        symbols: The subscribed symbols, normalized, in the order first asked.
        secrets: The access token and the stream token, masked in what Robinhood sends.
        opened_at: When the opening ended and the subscription was sent, on the client's
            clock.
    """

    connection: Connection
    symbols: tuple[str, ...]
    secrets: tuple[str, ...]
    opened_at: float


def _access_token(built: httpx2.Request) -> str:
    """The access token the built request carries in ``Authorization``, its scheme dropped."""
    scheme, _, token = built.headers.get("Authorization", "").partition(" ")
    return token if scheme.lower() == protocol.BEARER and token else scheme


def read_stream_token(state: ClientState) -> Routine[str]:
    """Read the stream token with the client's session: one hooked GET.

    Returns:
        The token, ``data.data.token`` of the answer.

    Raises:
        IncompleteResponseError: The answer has no token, or an empty one (field
            ``data.data.token``, no value).
        RequestFailedError: The request failed.
    """
    params = {"session_id": str(uuid.uuid4()), "session_type": "blackwidow"}
    answer: object = yield from request(state, "GET", protocol.TOKEN_URL, params=params)
    for key in ("data", "data", "token"):
        answer = cast("dict[str, object]", answer).get(key) if isinstance(answer, dict) else None
    if not isinstance(answer, str) or not answer:
        raise IncompleteResponseError("data.data.token")
    return answer


def _open(
    built: httpx2.Request, subprotocols: Sequence[str]
) -> Routine[Connection | httpx2.Response]:
    """Open the connection, mapping an httpx2 failure as ``send_attempt`` does, unchained."""
    failure: type[RequestFailedError] = RequestFailedError
    detail = ""
    try:
        return (yield from open_connection(built, subprotocols))
    except _MAPPED as exc:
        failure = next(kind for raised, kind in _FAILURES if isinstance(exc, raised))
        detail = type(exc).__name__
    # The kind phrase the exception's message starts with, as the request path logs it.
    kind = failure._phrase.lower()  # pyright: ignore[reportPrivateUsage]
    logger.debug(SEND_FAILED, "GET", redacted_url(protocol.STREAM_URL), kind)
    # Raised after the handler, so it chains neither httpx2's exception nor its request,
    # whose headers hold the access token.
    raise failure(method="GET", url=protocol.STREAM_URL, detail=detail)


def upgrade(state: ClientState) -> Routine[tuple[Connection, str]]:
    """Open the stream's WebSocket at C-2's fixed address, under the request path's policy.

    Returns:
        The open connection, and the access token it was opened with.

    Raises:
        RequestRefusedError: A status outside 200 to 299 other than a 429 or 503 retried,
            a second 401 included.
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        UnexpectedResponseError: A success status other than 101.
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport failure.
    """
    url = protocol.STREAM_URL
    settings = state.get(RequestSettings)
    hook = settings.session_hook
    retries, waited, resent, sends = 0, 0.0, False, 0
    while True:
        yield from hook.before_request(state)
        built = build_request(state, "GET", url, params=None, json=None, data=None)
        access_token = _access_token(built)
        answer = yield from _open(built, (protocol.BEARER, access_token))
        sends += 1
        if not isinstance(answer, httpx2.Response):
            logger.debug(SENT, "GET", redacted_url(url), SWITCHING_PROTOCOLS)
            return answer, access_token
        status = answer.status_code
        logger.debug(SENT, "GET", redacted_url(url), status)
        if status == UNAUTHORIZED and not resent:
            yield from hook.after_unauthorized(state, built)
            resent = True
            logger.info(RESENDING, "GET", redacted_url(url))
            continue
        if status in RETRY_STATUSES:
            asked = retry_after_seconds(
                next(iter(answer.headers.get_list("Retry-After")), None), now=state.clock.now()
            )
            pause = retry_wait(
                method="GET",
                retries=retries,
                waited=waited,
                asked=asked,
                max_retries=settings.max_retries,
            )
            if pause is None:
                raise RetryLaterError(
                    method="GET",
                    url=url,
                    status=status,
                    body=response_body(answer),
                    retry_after=asked,
                )
            logger.info(RETRYING, "GET", redacted_url(url), status, pause, sends + 1)
            yield from wait(pause)
            waited += pause
            retries += 1
            continue
        if not answer.is_success:
            raise RequestRefusedError(
                method="GET", url=url, status=status, body=response_body(answer)
            )
        raise UnexpectedResponseError(
            method="GET", url=url, status=status, body=response_body(answer), detail=NOT_SWITCHED
        )


def _handshake(
    state: ClientState, connection: Connection, stream_token: str, symbols: Sequence[str]
) -> Routine[None]:
    """Authorize, open the feed channel and subscribe, within the client's read bound."""
    # request_timeout bounds each of the four waits, the read included.
    read = cast("float", request_timeout(state.get(RequestSettings), state.http).read)
    deadline = state.clock.now() + read
    for message in (
        protocol.setup_message(),
        protocol.auth_message(stream_token),
        protocol.md_setup_message(),
    ):
        yield from send_message(connection, message)
    yield from _await_kind(state, connection, Kind.AUTHORIZED, deadline)
    yield from send_message(connection, protocol.channel_request_message())
    yield from _await_kind(state, connection, Kind.OPENED, deadline)
    for message in (
        protocol.aggregation_message(),
        protocol.event_fields_message(),
        protocol.subscription_message(symbols),
    ):
        yield from send_message(connection, message)


def _await_kind(
    state: ClientState, connection: Connection, wanted: Kind, deadline: float
) -> Routine[None]:
    """Wait for a message of ``wanted`` kind; any other is a sign of life, and waited past."""
    while True:
        try:
            received = yield from receive_message(connection, deadline - state.clock.now())
        except WebSocketNetworkError:
            received = None
        if received is None:
            # Raised after the handler: the opening isn't complete, so it is a failed request.
            raise ConnectionFailedError(
                method="GET", url=protocol.STREAM_URL, detail=WebSocketNetworkError.__name__
            )
        if isinstance(received, Quiet):
            raise RequestTimeoutError(method="GET", url=protocol.STREAM_URL, detail=NO_HANDSHAKE)
        if protocol.kind_of(protocol.read_message(received)) is wanted:
            return


def closing(connection: Connection, routine: Routine[_T]) -> Routine[_T]:
    """Run ``routine``; if it raises, close ``connection`` first, then raise the same exception.

    Only an ``Exception`` is caught: on a cancellation the connection closes itself, and
    the routine is closed without another effect.
    """
    try:
        return (yield from routine)
    except Exception as exc:
        failure = exc
    yield from close_connection(connection)
    raise failure


def open_subscription(state: ClientState, input_symbols: object) -> Routine[Subscription]:
    """Check and look up the symbols, open the stream and subscribe: ``stream_quotes``' opening.

    Args:
        state: The client's state.
        input_symbols: One symbol, or an iterable of symbols, as ``get_quotes`` takes them.

    Returns:
        The open subscription.

    Raises:
        TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
        ValueError: A symbol is empty after trimming, or the set is empty; nothing is sent.
        UnknownQuoteSymbolsError: Robinhood doesn't know a symbol; nothing is opened.
        IncompleteResponseError: An answer lacks what the opening needs.
        RequestFailedError: A request, the upgrade or the handshake failed.
    """
    symbols = normalize_symbols(input_symbols)
    if not symbols:
        raise ValueError(EMPTY_SET)
    refs = yield from instrument_refs_for_symbols(state, symbols)
    unknown = [ref.symbol for ref in refs if isinstance(ref, UnknownSymbol)]
    if unknown:
        raise UnknownQuoteSymbolsError(unknown)
    stream_token = yield from read_stream_token(state)
    connection, access_token = yield from upgrade(state)
    yield from closing(connection, _handshake(state, connection, stream_token, symbols))
    return Subscription(connection, tuple(symbols), (access_token, stream_token), state.clock.now())
