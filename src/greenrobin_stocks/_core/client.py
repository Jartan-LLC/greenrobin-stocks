"""The core bases of ``Client`` and ``AsyncClient``, and the login guard for their methods."""

import functools
import inspect
from collections.abc import Callable
from types import TracebackType
from typing import Any, Concatenate, ParamSpec, Self, TypeVar, cast

from greenrobin_stocks._core.drivers import run_async, run_sync
from greenrobin_stocks._core.effects import Routine
from greenrobin_stocks._core.errors import GreenrobinStocksError
from greenrobin_stocks._core.state import ClientState, async_http, sync_http

_T = TypeVar("_T")
_P = ParamSpec("_P")
_R = TypeVar("_R")


class SyncCore:
    """The base of ``Client``: one state, run by the blocking driver.

    A subclass sets ``_state`` in its ``__init__``; its methods run routines with ``_run``.
    """

    _state: ClientState

    def _run(self, routine: Routine[_T]) -> _T:
        return run_sync(self._state, routine)

    def close(self) -> None:
        """Close the httpx2 client this client built; one passed in by its caller stays open."""
        if self._state.owns_http:
            sync_http(self._state).close()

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


class AsyncCore:
    """The base of ``AsyncClient``: one state, run by the awaiting driver.

    A subclass sets ``_state`` in its ``__init__``; its methods await ``_run``.
    """

    _state: ClientState

    async def _run(self, routine: Routine[_T]) -> _T:
        return await run_async(self._state, routine)

    async def close(self) -> None:
        """Close the httpx2 client this client built; one passed in by its caller stays open."""
        if self._state.owns_http:
            await async_http(self._state).aclose()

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


_Core = TypeVar("_Core", bound=SyncCore | AsyncCore)


class LoginRequiredError(GreenrobinStocksError):
    """A method that needs a logged-in client was called on one that isn't logged in."""


def _check_login(client: SyncCore | AsyncCore, name: str) -> None:
    if not client._state.logged_in:  # pyright: ignore[reportPrivateUsage] -- the guard reads the guarded client's own state
        msg = f"{name} can only be called when logged in"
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
