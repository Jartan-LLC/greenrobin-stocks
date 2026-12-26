"""The core bases of ``Client`` and ``AsyncClient``, the login guard and the tracked stream close."""

import functools
import inspect
import warnings
from collections.abc import Callable
from types import TracebackType
from typing import Any, Concatenate, ParamSpec, Self, TypeVar, cast

from greenrobin_stocks._core.connection import Connection
from greenrobin_stocks._core.drivers import run_async, run_sync
from greenrobin_stocks._core.effects import Routine, close_connection
from greenrobin_stocks._core.errors import LoginRequiredError
from greenrobin_stocks._core.state import ClientState, async_http, sync_http

_T = TypeVar("_T")
_P = ParamSpec("_P")
_R = TypeVar("_R")


class _StateOwner:
    """The one base declaring a client's state, which both core bases derive from.

    A client garbage-collected with streams it opened still open emits a ``ResourceWarning``,
    as an unclosed file does: nothing closes those streams for it. One closed, or that has
    no stream open, emits none.
    """

    _state: ClientState

    def __del__(self) -> None:
        # A constructor that raised may have set no state.
        state: ClientState | None = getattr(self, "_state", None)
        if state is not None and state.open_streams():
            warnings.warn(
                f"unclosed {self!r}: its streams are still open; close the client",
                ResourceWarning,
                stacklevel=1,
                source=self,
            )


class SyncCore(_StateOwner):
    """The base of ``Client``: one state, run by the blocking driver.

    A subclass sets ``_state``, which ``_StateOwner`` declares, in its ``__init__``; its
    methods run routines with ``_run``.
    """

    def _run(self, routine: Routine[_T]) -> _T:
        return run_sync(self._state, routine)

    def close(self) -> None:
        """Close every stream the client opened, then the httpx2 client it built.

        Each open stream's connection is closed, in the order the streams opened, as the
        stream's own close does: a wait for its next update ends with no update, and
        Robinhood gets close frame 1000. A stream still opening is closed too, once its
        connection is open, and its ``stream_quotes`` call raises ``ConnectionFailedError``.
        A stream already closing elsewhere is waited for. Closing again closes nothing new.

        Once the close has begun, the client is closed for good: every later method that
        sends a request, ``stream_quotes`` included, raises ``ConnectionFailedError`` and
        sends nothing, whichever httpx2 client the client uses, its own or the caller's
        ``http_client``. A request already sent isn't cut short: on the caller's
        ``http_client`` it is answered, and closing the client's own httpx2 client may end it
        as a lost connection would.

        The streams are closed also when the caller passed ``http_client``, which stays open
        for the caller to close; closing such an ``http_client`` directly, without this
        close, is outside the library's control and can leave a stream's read blocked.

        When a close raises, the others are still attempted, and the first exception is
        raised after them. An interrupt or a cancellation propagates at once, leaving the
        rest for a later close.
        """
        state = self._state
        state.mark_closed()
        failure: Exception | None = None
        state.wait_no_upgrades()
        for connection in state.open_streams():
            try:
                close_stream_sync(state, connection)
            except Exception as exc:
                failure = failure or exc
        if state.owns_http:
            try:
                sync_http(state).close()
            except Exception as exc:
                failure = failure or exc
        if failure is not None:
            raise failure

    def __enter__(self) -> Self:
        """Return the client, to be closed when the ``with`` block exits."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the client, also when the block raised."""
        self.close()


class AsyncCore(_StateOwner):
    """The base of ``AsyncClient``: one state, run by the awaiting driver.

    A subclass sets ``_state``, which ``_StateOwner`` declares, in its ``__init__``; its
    methods await ``_run``.
    """

    async def _run(self, routine: Routine[_T]) -> _T:
        return await run_async(self._state, routine)

    async def close(self) -> None:
        """Close every stream the client opened, then the httpx2 client it built.

        Each open stream's connection is closed, in the order the streams opened, as the
        stream's own close does: a wait for its next update ends with no update, and
        Robinhood gets close frame 1000. A stream still opening is closed too, once its
        connection is open, and its ``stream_quotes`` call raises ``ConnectionFailedError``.
        A stream already closing elsewhere is waited for. Closing again closes nothing new.

        Once the close has begun, the client is closed for good: every later method that
        sends a request, ``stream_quotes`` included, raises ``ConnectionFailedError`` and
        sends nothing, whichever httpx2 client the client uses, its own or the caller's
        ``http_client``. A request already sent isn't cut short: on the caller's
        ``http_client`` it is answered, and closing the client's own httpx2 client may end it
        as a lost connection would.

        The streams are closed also when the caller passed ``http_client``, which stays open
        for the caller to close; closing such an ``http_client`` directly, without this
        close, is outside the library's control and cuts a stream's connection,
        so the stream raises ``QuoteStreamEndedError``.

        When a close raises, the others are still attempted, and the first exception is
        raised after them. An interrupt or a cancellation propagates at once, leaving the
        rest for a later close.
        """
        state = self._state
        state.mark_closed()
        failure: Exception | None = None
        await state.await_no_upgrades()
        for connection in state.open_streams():
            try:
                await close_stream_async(state, connection)
            except Exception as exc:
                failure = failure or exc
        if state.owns_http:
            try:
                await async_http(state).aclose()
            except Exception as exc:
                failure = failure or exc
        if failure is not None:
            raise failure

    async def __aenter__(self) -> Self:
        """Return the client, to be closed when the ``async with`` block exits."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the client, also when the block raised."""
        await self.close()


def close_stream_sync(state: ClientState, connection: Connection) -> None:
    """Close a stream connection of a ``Client`` with code 1000, then forget it.

    Returns once the connection is released, also when another thread was already closing
    it. The state forgets it whether the close returns or raises.

    Args:
        state: The client's state, on an ``httpx2.Client``.
        connection: A connection the client opened.
    """
    try:
        run_sync(state, close_connection(connection))
    finally:
        state.remove_stream(connection)


async def close_stream_async(state: ClientState, connection: Connection) -> None:
    """Close a stream connection of an ``AsyncClient``, as ``close_stream_sync`` does.

    Args:
        state: The client's state, on an ``httpx2.AsyncClient``.
        connection: A connection the client opened.
    """
    try:
        await run_async(state, close_connection(connection))
    finally:
        state.remove_stream(connection)


_Core = TypeVar("_Core", bound=SyncCore | AsyncCore)


class _LoginReader(_StateOwner):
    # A subclass of the class declaring ``_state`` may read it under pyright strict, so the
    # guard reads the flag here. Never instantiated, and in neither client's bases.
    @staticmethod
    def logged_in(owner: _StateOwner) -> bool:
        return owner._state.logged_in


def _check_login(client: SyncCore | AsyncCore, name: str) -> None:
    if not _LoginReader.logged_in(client):
        msg = f"{name} needs a logged-in client: call login() first"
        raise LoginRequiredError(msg)


def requires_login(
    method: Callable[Concatenate[_Core, _P], _R],
) -> Callable[Concatenate[_Core, _P], _R]:
    """Guard a client method, sync or coroutine, so it runs only on a logged-in client.

    The check reads the method's own client before the body runs; for a coroutine method,
    when it is awaited, before any effect. The guarded method keeps its signature, its name
    and whether it is a coroutine function.

    Args:
        method: A method of a ``SyncCore`` or ``AsyncCore`` subclass.

    Returns:
        The guarded method. It raises ``LoginRequiredError``, naming the method, when the
        client isn't logged in.
    """
    name = method.__name__
    if inspect.iscoroutinefunction(method):
        coroutine = cast("Callable[..., Any]", method)

        @functools.wraps(method)
        async def guarded_coroutine(self: _Core, *args: _P.args, **kwargs: _P.kwargs) -> object:
            _check_login(self, name)
            return await coroutine(self, *args, **kwargs)

        return cast("Callable[Concatenate[_Core, _P], _R]", guarded_coroutine)

    @functools.wraps(method)
    def guarded(self: _Core, *args: _P.args, **kwargs: _P.kwargs) -> _R:
        _check_login(self, name)
        return method(self, *args, **kwargs)

    return guarded
