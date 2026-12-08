"""Effects a routine yields, and one typed sub-routine per effect.

A routine is a generator that yields effects and returns its result. A driver answers each
effect and sends the answer back in. Pyright can't type a generator's answer per yield, so a
routine never reads one itself: it calls a sub-routine with ``yield from``, which returns the
answer with its precise type.
"""

from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass
from typing import Protocol, TypeAlias, TypeVar, cast

import httpx2

from greenrobin_stocks._core.connection import NORMAL_CLOSURE, Connection, Received

_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class SendEffect:
    """Send ``request`` on the client's httpx2 client, as it is; the answer is the response.

    Attributes:
        request: The request to send.
        follow_redirects: Whether this send follows redirects. ``None`` keeps the httpx2
            client's own setting; ``True`` or ``False`` overrides it for this send only.
        client_auth: Whether the httpx2 client's own ``auth`` applies to this send; ``False``
            sends it with ``auth=None``, so that ``auth`` adds no ``Authorization``.
    """

    request: httpx2.Request
    follow_redirects: bool | None = None
    client_auth: bool = True


@dataclass(frozen=True, slots=True)
class WaitEffect:
    """Wait ``seconds`` on the client's clock; the answer is ``None``."""

    seconds: float


@dataclass(frozen=True, slots=True)
class BlockingEffect:
    """Run ``call``, which may block, off the event loop; the answer is what it returns."""

    call: Callable[[], object]


@dataclass(frozen=True, slots=True)
class LockEffect:
    """Acquire the process-wide lock named ``name``; the answer is its ``LockHandle``."""

    name: str


@dataclass(frozen=True, slots=True)
class OpenEffect:
    """Open a WebSocket with ``request``, offering ``subprotocols``.

    The answer is the ``Connection``, or the response if the server didn't switch protocols.
    """

    request: httpx2.Request
    subprotocols: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ReceiveEffect:
    """Wait for ``connection``'s next message, at most ``seconds`` on the client's clock."""

    connection: Connection
    seconds: float


@dataclass(frozen=True, slots=True)
class MessageEffect:
    """Send ``message`` on ``connection``, as one text frame; the answer is ``None``."""

    connection: Connection
    message: str


@dataclass(frozen=True, slots=True)
class CloseEffect:
    """Close ``connection`` with ``code`` and ``reason``; the answer is ``None``."""

    connection: Connection
    code: int
    reason: str


Effect: TypeAlias = (
    SendEffect
    | WaitEffect
    | BlockingEffect
    | LockEffect
    | OpenEffect
    | ReceiveEffect
    | MessageEffect
    | CloseEffect
)
Routine: TypeAlias = Generator[Effect, object, _T]


class LockHandle(Protocol):
    """A held named lock. It is not re-entrant; release it in ``finally``."""

    def release(self) -> None:
        """Release the lock, at once."""
        ...


def send(
    request: httpx2.Request, *, follow_redirects: bool | None = None, client_auth: bool = True
) -> Routine[httpx2.Response]:
    """Send ``request`` and return the response.

    Args:
        request: The request, built with the client's httpx2 client and complete: the driver
            adds no header, timeout or auth.
        follow_redirects: Whether this send follows redirects. ``None``, the default, keeps
            the httpx2 client's own setting. ``False`` returns a redirect as the response,
            ``next_request`` set, after one send and no hop; ``True`` follows it.
        client_auth: Whether the httpx2 client's own ``auth`` applies to this send.
            ``True``, the default, keeps it; ``False`` sends with ``auth=None``.

    Returns:
        The response, as the httpx2 client returned it.
    """
    response = yield SendEffect(request, follow_redirects, client_auth)
    return cast("httpx2.Response", response)


def wait(seconds: float) -> Routine[None]:
    """Wait ``seconds`` on the client's clock; a negative wait is no wait.

    Args:
        seconds: How long to wait.
    """
    yield WaitEffect(seconds)


def blocking(call: Callable[[], _T]) -> Routine[_T]:
    """Run ``call``, which may block, and return what it returns.

    ``Client`` runs it inline; ``AsyncClient`` runs it on a worker thread with the caller's
    context copied, so two blocking calls of one routine may run on different threads. A
    cancellation that reaches ``AsyncClient`` during the call waits for the call to end, so
    the locks the routine holds around it stay held until then.

    Args:
        call: The callable to run, taking no argument.

    Returns:
        What ``call`` returned.
    """
    result = yield BlockingEffect(call)
    return cast("_T", result)


def lock(name: str) -> Routine[LockHandle]:
    """Acquire the lock named ``name``, shared by every client of one kind in the process.

    ``Client``s share a thread lock per name; ``AsyncClient``s on one event loop share an
    asyncio lock per name. Neither excludes the other kind or another process.

    Args:
        name: The lock's name, such as a session file's path.

    Returns:
        The held lock's handle.
    """
    handle = yield LockEffect(name)
    return cast("LockHandle", handle)


def open_connection(
    request: httpx2.Request, subprotocols: Sequence[str]
) -> Routine[Connection | httpx2.Response]:
    """Open a WebSocket that stays open until closed, with ``request``, on the client's client.

    The driver sets the WebSocket handshake headers over the request's own, ``subprotocols``
    in ``Sec-WebSocket-Protocol``, and sends it on the client's httpx2 client, with the
    request's own headers and bound. An httpx2 failure, a timeout among them, is raised
    into the routine as ``send`` raises it.

    Args:
        request: A GET built with the client's httpx2 client, as the request path builds it.
        subprotocols: The subprotocols to offer, in order.

    Returns:
        On 101, the open ``Connection``, of the client's kind. Otherwise the response, its
        body read and the response closed, for the routine to judge as it judges an answer.
    """
    answer = yield OpenEffect(request, tuple(subprotocols))
    return cast("Connection | httpx2.Response", answer)


def receive_message(connection: Connection, seconds: float) -> Routine[Received]:
    """Wait for ``connection``'s next text message, at most ``seconds`` on the client's clock.

    Messages come one at a time, in the order received; a negative wait is no wait.

    Args:
        connection: A connection this client's driver opened.
        seconds: The bound, measured on the client's clock.

    Returns:
        The message; ``Quiet.SILENT`` once the bound has passed with none; or
        ``Quiet.STOPPED`` once the connection is stopped (``Connection.stop``, from
        another thread or task too) or closed.

    Raises:
        httpx2.websockets.WebSocketDisconnect: The server closed the connection, ``code``
            and ``reason`` its own, or httpx2 did for a message over the bound
            (``closed_over_bound``). Each later wait raises it again.
        httpx2.websockets.WebSocketNetworkError: The transport failed; each later wait
            raises it again.
        httpx2.websockets.WebSocketInvalidTypeReceived: The server sent a frame that isn't
            text; each later wait raises it again.
    """
    answer = yield ReceiveEffect(connection, seconds)
    return cast("Received", answer)


def send_message(connection: Connection, message: str) -> Routine[None]:
    """Send ``message`` on ``connection`` as one text frame.

    Args:
        connection: A connection this client's driver opened.
        message: The text to send.

    Raises:
        httpx2.websockets.WebSocketNetworkError: The write failed, a write the peer didn't
            take within the client's write timeout among them; each later wait raises it
            too.
        wsproto.utilities.LocalProtocolError: The connection had already closed; httpx2
            raises wsproto's error unwrapped.
    """
    yield MessageEffect(connection, message)


def close_connection(
    connection: Connection, code: int = NORMAL_CLOSURE, reason: str = ""
) -> Routine[None]:
    """Close ``connection``: later waits give ``Quiet.STOPPED``; closing again does nothing.

    Args:
        connection: A connection this client's driver opened.
        code: The close frame's code.
        reason: The close frame's reason.
    """
    yield CloseEffect(connection, code, reason)
