"""Opening a quote subscription: the checks, the lookup, the token read, the upgrade, the handshake.

``open_subscription`` runs these steps in order and returns the open ``Subscription``,
once the one ``FEED_SUBSCRIPTION`` is sent; no reply to it is awaited. Nothing is sent for
a bad or empty set, and nothing is opened for an unknown symbol.

``upgrade`` runs ``open_connection`` through the request path's ``attempt_with``, so the
upgrade gets every request's policy, failure classes and ``attempt`` records: the session
hook, the request built by ``build_request`` (package headers, the library's ``User-Agent``,
the client's bound), the 401 resend and the GET retry policy for a 429 or 503. Its send
doesn't go through ``send_gated``, so httpx2's own ``HTTP Request:`` record of it keeps the
URL as httpx2 writes it: the stream's fixed address, which has no query. Nothing here logs
a token, a header or a message body.

From the upgrade on, every failure closes the connection before it is raised.
"""

import uuid
from dataclasses import dataclass, field
from typing import Final, TypeVar, cast

import httpx2
from httpx2.websockets import HTTPXWSException, WebSocketNetworkError

# httpx2 raises wsproto's error unwrapped for a send on a connection that has ended.
from wsproto.utilities import LocalProtocolError

from greenrobin_stocks._core import (
    ClientState,
    Connection,
    Quiet,
    Routine,
    close_connection,
    open_connection,
    receive_message,
    send_message,
)
from greenrobin_stocks._market_data import (
    UnknownSymbol,
    instrument_refs_for_symbols,
    normalize_symbols,
)
from greenrobin_stocks._models.base import UnreadableFieldError
from greenrobin_stocks._request import (
    ConnectionFailedError,
    IncompleteResponseError,
    RequestRefusedError,
    RequestSettings,
    RequestTimeoutError,
    UnexpectedResponseError,
    attempt_with,
    build_request,
    request,
    request_timeout,
    response_body,
)
from greenrobin_stocks._streaming import protocol
from greenrobin_stocks._streaming.errors import UnknownQuoteSymbolsError
from greenrobin_stocks._streaming.protocol import Kind

_T = TypeVar("_T")

EMPTY_SET: Final = "stream_quotes needs at least one symbol; the set is empty"
NOT_SWITCHED: Final = "the server didn't switch to a WebSocket"
NO_HANDSHAKE: Final = "the stream didn't open within the read bound"
_TOKEN_PATH: Final = ("data", "data", "token")
_TOKEN_FIELD: Final = ".".join(_TOKEN_PATH)


@dataclass(frozen=True)
class Subscription:
    """An open subscription, as the opening hands it to a stream.

    Attributes:
        connection: The open connection.
        symbols: The subscribed symbols, normalized, in the order first asked.
        access_token: The access token the connection was opened with; not in the repr.
        stream_token: The token the stream was authorized with; not in the repr.
        opened_at: When the opening ended and the subscription was sent, on the client's
            clock.
    """

    connection: Connection
    symbols: tuple[str, ...]
    access_token: str = field(repr=False)
    stream_token: str = field(repr=False)
    opened_at: float

    @property
    def tokens(self) -> tuple[str, str]:
        """Both tokens, to be masked in what Robinhood sends."""
        return self.access_token, self.stream_token


def _access_token(built: httpx2.Request) -> str:
    """The access token the built request carries in ``Authorization``, its scheme dropped."""
    return built.headers.get("Authorization", "").partition(" ")[2]


def _token_path(depth: int) -> str:
    """The token read's answer, or the field ``depth`` keys into it, as an error names it."""
    return ".".join(("stream token answer", *_TOKEN_PATH[:depth]))


def read_stream_token(state: ClientState) -> Routine[str]:
    """Read the stream token with the client's session: one hooked GET.

    Returns:
        The token, ``data.data.token`` of the answer.

    Raises:
        IncompleteResponseError: The answer has no token, or an empty one (field
            ``data.data.token``, no value).
        UnreadableFieldError: The answer, its ``data`` or its ``data.data`` isn't a JSON
            object, or the token isn't a string.
        RequestFailedError: The request failed.
    """
    params = {"session_id": str(uuid.uuid4()), "session_type": "blackwidow"}
    value: object = yield from request(state, "GET", protocol.TOKEN_URL, params=params)
    for depth, key in enumerate(_TOKEN_PATH):
        if not isinstance(value, dict):
            msg = f"{_token_path(depth)}: expected a JSON object"
            raise UnreadableFieldError(msg)
        value = cast("dict[str, object]", value).get(key)
        if value is None:
            raise IncompleteResponseError(_TOKEN_FIELD)
    if not isinstance(value, str):
        msg = f"{_token_path(len(_TOKEN_PATH))}: expected a string"
        raise UnreadableFieldError(msg)
    if not value:
        raise IncompleteResponseError(_TOKEN_FIELD)
    return value


def upgrade(state: ClientState, opened: list[Connection]) -> Routine[tuple[Connection, str]]:
    """Open the stream's WebSocket at its fixed address, under the request path's policy.

    Args:
        state: The client's state.
        opened: Gets the connection appended as soon as it is open.

    Returns:
        The open connection, and the access token it was opened with.

    Raises:
        RequestRefusedError: A status outside 200 to 299 other than a 429 or 503 retried,
            a second 401 included.
        RetryLaterError: A 429 or 503 the retry policy doesn't absorb.
        UnexpectedResponseError: A success status other than 101, or an answer httpx2
            couldn't decode.
        RequestTimeoutError: httpx2 timed out.
        ConnectionFailedError: Any other transport failure.
    """
    url = protocol.STREAM_URL

    def build() -> httpx2.Request:
        return build_request(state, "GET", url, params=None, json=None, data=None)

    def open_built(built: httpx2.Request) -> Routine[tuple[Connection, str] | httpx2.Response]:
        token = _access_token(built)
        answer = yield from open_connection(built, (protocol.BEARER, token))
        if isinstance(answer, httpx2.Response):
            return answer
        opened.append(answer)
        return answer, token

    answer = yield from attempt_with(state, "GET", url, hooked=True, build=build, send=open_built)
    if not isinstance(answer, httpx2.Response):
        return answer
    status = answer.status_code
    if not answer.is_success:
        raise RequestRefusedError(method="GET", url=url, status=status, body=response_body(answer))
    raise UnexpectedResponseError(
        method="GET", url=url, status=status, body=response_body(answer), detail=NOT_SWITCHED
    )


def try_send(connection: Connection, message: str) -> Routine[bool]:
    """Send ``message``; ``False`` if the connection had already ended, so it can't be sent.

    A send after Robinhood closed the connection, or after it was lost, fails; the next
    wait then raises how it ended, so the failed send itself is not the end reported.
    """
    try:
        yield from send_message(connection, message)
    except (WebSocketNetworkError, LocalProtocolError):
        return False
    return True


def _handshake(
    state: ClientState,
    connection: Connection,
    symbols: tuple[str, ...],
    *,
    access_token: str,
    stream_token: str,
) -> Routine[None]:
    """Authorize, open the feed channel and subscribe, within the client's read bound."""
    secrets = (access_token, stream_token)
    # request_timeout's read bound limits the whole handshake: every wait shares one deadline.
    read = cast("float", request_timeout(state.get(RequestSettings), state.http).read)
    deadline = state.clock.now() + read
    steps: tuple[tuple[tuple[str, ...], Kind | None], ...] = (
        (
            (
                protocol.setup_message(),
                protocol.auth_message(stream_token),
                protocol.md_setup_message(),
            ),
            Kind.AUTHORIZED,
        ),
        ((protocol.channel_request_message(),), Kind.OPENED),
        (
            (
                protocol.aggregation_message(),
                protocol.event_fields_message(),
                protocol.subscription_message(symbols),
            ),
            None,
        ),
    )
    for messages, reply in steps:
        for message in messages:
            if not (yield from try_send(connection, message)):
                # Waits for the end the failed send met; no message is the one wanted.
                yield from _await_kind(state, connection, None, deadline, secrets)
        if reply is not None:
            yield from _await_kind(state, connection, reply, deadline, secrets)


def _await_kind(
    state: ClientState,
    connection: Connection,
    wanted: Kind | None,
    deadline: float,
    secrets: tuple[str, ...],
) -> Routine[None]:
    """Wait for a message of ``wanted`` kind, raising on an end; ``None`` for none.

    ``UNAUTHORIZED`` is the server's initial state, waited past like any other sign of
    life; the ends raise.

    Raises:
        QuoteStreamEndedError: Robinhood closed the connection or the channel, refused a
            message or sent one the library can't read.
        ConnectionFailedError: The connection was lost: the opening isn't complete.
        RequestTimeoutError: ``deadline`` passed on the client's clock.
    """
    while True:
        try:
            received = yield from receive_message(connection, deadline - state.clock.now())
        except HTTPXWSException as exc:
            failure = exc
        else:
            if isinstance(received, Quiet):
                raise RequestTimeoutError(
                    method="GET", url=protocol.STREAM_URL, detail=NO_HANDSHAKE
                )
            message = protocol.read_message(received)
            kind = protocol.kind_of(message)
            if kind is wanted:
                return
            end = protocol.ended_by(kind, message, secrets)
            if end is not None:
                raise end
            continue
        # Raised after the handler, so it doesn't chain httpx2's exception.
        end = protocol.failed_receive(failure, secrets)
        if end is None:
            raise ConnectionFailedError(
                method="GET", url=protocol.STREAM_URL, detail=WebSocketNetworkError.__name__
            )
        raise end


def closing(connection: Connection, routine: Routine[_T]) -> Routine[_T]:
    """Run ``routine``; if it raises, close ``connection`` first, then raise the same exception.

    Only an ``Exception`` is caught, because a routine that a cancellation or an interrupt
    closes may yield no further effect. Such a ``BaseException`` passes through without
    closing the connection here: the connection's own ``receive`` and ``send`` close on one
    raised during an effect, and ``Client.stream_quotes`` and ``QuoteStream.__next__``
    close after one raised between effects.
    """
    try:
        return (yield from routine)
    except Exception as exc:
        failure = exc
    yield from close_connection(connection)
    raise failure


def open_subscription(
    state: ClientState, input_symbols: object, opened: list[Connection]
) -> Routine[Subscription]:
    """Check and look up the symbols, open the stream and subscribe: ``stream_quotes``' opening.

    Args:
        state: The client's state.
        input_symbols: One symbol, or an iterable of symbols, as ``get_quotes`` takes them.
        opened: Gets the connection appended as soon as it is open, so the caller can close
            it after an interrupt the opening's own code raised between two effects.

    Returns:
        The open subscription.

    Raises:
        TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
        ValueError: A symbol is empty after trimming or holds a comma, or the set is empty;
            nothing is sent.
        UnknownQuoteSymbolsError: Robinhood doesn't know a symbol; nothing is opened.
        IncompleteResponseError: An answer lacks what the opening needs.
        UnreadableFieldError: The token read's answer, its ``data`` or its ``data.data``
            isn't a JSON object, or its token isn't a string.
        UnexpectedResponseError: The lookup's answer has no ``results`` list, or doesn't
            match the symbols one to one.
        RequestFailedError: A request, the upgrade or the handshake failed.
        QuoteStreamEndedError: The stream ended during the handshake.
    """
    symbols = normalize_symbols(input_symbols)
    if not symbols:
        raise ValueError(EMPTY_SET)
    refs = yield from instrument_refs_for_symbols(state, symbols)
    unknown = [ref.symbol for ref in refs if isinstance(ref, UnknownSymbol)]
    if unknown:
        raise UnknownQuoteSymbolsError(unknown)
    stream_token = yield from read_stream_token(state)
    connection, access_token = yield from upgrade(state, opened)
    subscribed = tuple(symbols)
    handshake = _handshake(
        state, connection, subscribed, access_token=access_token, stream_token=stream_token
    )
    yield from closing(connection, handshake)
    return Subscription(connection, subscribed, access_token, stream_token, state.clock.now())
