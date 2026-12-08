"""Effects a routine yields, and one typed sub-routine per effect.

A routine is a generator that yields effects and returns its result. A driver answers each
effect and sends the answer back in. Pyright can't type a generator's answer per yield, so a
routine never reads one itself: it calls a sub-routine with ``yield from``, which returns the
answer with its precise type.
"""

from collections.abc import Callable, Generator
from dataclasses import dataclass
from typing import Protocol, TypeAlias, TypeVar, cast

import httpx2

_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class SendEffect:
    """Send ``request`` on the client's httpx2 client, as it is; the answer is the response."""

    request: httpx2.Request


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


Effect: TypeAlias = SendEffect | WaitEffect | BlockingEffect | LockEffect
Routine: TypeAlias = Generator[Effect, object, _T]


class LockHandle(Protocol):
    """A held named lock. It is not re-entrant; release it in ``finally``."""

    def release(self) -> None:
        """Release the lock, at once."""
        ...


def send(request: httpx2.Request) -> Routine[httpx2.Response]:
    """Send ``request`` and return the response.

    Args:
        request: The request, built with the client's httpx2 client and complete: the driver
            adds no header, timeout, auth or redirect setting.

    Returns:
        The response, as the httpx2 client returned it.
    """
    response = yield SendEffect(request)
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
