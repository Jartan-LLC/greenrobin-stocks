"""The two drivers: each runs a routine to its result, answering its effects.

``run_sync`` performs each effect blocking, in the calling thread; ``run_async`` awaits it in
the calling task, so a context variable the routine sets around a send is seen during it.

Failures: an ``Exception`` raised while performing an effect is thrown into the routine at
its ``yield`` from outside any handler of the driver, so the driver adds no ``__context__`` or
``__cause__``; the routine's own exception reaches the caller unchanged. Any other
``BaseException`` (cancellation, ``KeyboardInterrupt``) closes the routine, so its
``finally`` blocks run and its locks are released, and propagates. A worker thread can't be
stopped, so a task cancelled during a blocking call waits for the call to end first: the
routine's locks stay held while it runs.
"""

import asyncio
import contextlib
import contextvars
import threading
import weakref
from collections.abc import Callable
from typing import TypeVar, cast

import httpx2

from greenrobin_stocks._core.effects import (
    BlockingEffect,
    Effect,
    LockEffect,
    Routine,
    SendEffect,
    WaitEffect,
)
from greenrobin_stocks._core.state import ClientState

_T = TypeVar("_T")

# One lock per name for the process's life, and per loop for asyncio locks. That holds
# while the names are session-file paths (the sessions package, the only consumer); a
# consumer naming locks without bound would need entries dropped once released.
_registry_lock = threading.Lock()
_thread_locks: dict[str, threading.Lock] = {}
_loop_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = (
    weakref.WeakKeyDictionary()
)


def _thread_lock(name: str) -> threading.Lock:
    with _registry_lock:
        found = _thread_locks.get(name)
        if found is None:
            found = _thread_locks[name] = threading.Lock()
        return found


def _loop_lock(name: str) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    with _registry_lock:
        locks = _loop_locks.get(loop)
        if locks is None:
            locks = _loop_locks[loop] = {}
        found = locks.get(name)
        if found is None:
            found = locks[name] = asyncio.Lock()
        return found


def sync_http(state: ClientState) -> httpx2.Client:
    """Return the state's httpx2 client, which a sync driver needs to be an ``httpx2.Client``.

    Raises:
        TypeError: The state holds an ``httpx2.AsyncClient``.
    """
    http = state.http
    if not isinstance(http, httpx2.Client):
        msg = "the sync driver needs a state on an httpx2.Client"
        raise TypeError(msg)
    return http


def async_http(state: ClientState) -> httpx2.AsyncClient:
    """Return the state's httpx2 client, which the async driver needs to be async.

    Raises:
        TypeError: The state holds an ``httpx2.Client``.
    """
    http = state.http
    if not isinstance(http, httpx2.AsyncClient):
        msg = "the async driver needs a state on an httpx2.AsyncClient"
        raise TypeError(msg)
    return http


def _perform_sync(
    http: httpx2.Client, state: ClientState, effect: Effect, unsent: list[threading.Lock]
) -> object:
    match effect:
        case SendEffect(request):
            return http.send(request)
        case WaitEffect(seconds):
            state.clock.sleep(seconds)
            return None
        case BlockingEffect(call):
            return call()
        case LockEffect(name):
            held = _thread_lock(name)
            held.acquire()
            unsent.append(held)
            return held


async def _blocking_to_its_end(call: Callable[[], object]) -> object:
    # As ``asyncio.to_thread``, but on the executor's own future: a task wrapping the call
    # would raise a ``KeyboardInterrupt`` from it out of the event loop, not into the routine.
    work = asyncio.get_running_loop().run_in_executor(None, contextvars.copy_context().run, call)
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        while not work.done():
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.wait((work,))
        if not work.cancelled():
            # Retrieved, so a failure after the cancellation isn't logged as never retrieved.
            work.exception()
        raise


async def _perform_async(http: httpx2.AsyncClient, state: ClientState, effect: Effect) -> object:
    match effect:
        case SendEffect(request):
            return await http.send(request)
        case WaitEffect(seconds):
            await state.clock.asleep(seconds)
            return None
        case BlockingEffect(call):
            return await _blocking_to_its_end(call)
        case LockEffect(name):
            held = _loop_lock(name)
            await held.acquire()
            return held


def _resume(routine: Routine[_T], answer: object, failure: Exception | None) -> Effect:
    if failure is None:
        return routine.send(answer)
    return routine.throw(failure)


def run_sync(state: ClientState, routine: Routine[_T]) -> _T:
    """Run ``routine`` to its result, performing each effect blocking.

    Args:
        state: The client's state, on an ``httpx2.Client``.
        routine: The routine to run.

    Returns:
        The routine's result.

    Raises:
        TypeError: The state is on an ``httpx2.AsyncClient``; the routine doesn't start.
    """
    http = sync_http(state)
    answer: object = None
    failure: Exception | None = None
    # A thread lock acquired for the routine stays here until the routine is resumed with
    # it: an interrupt in between (Ctrl-C in a REPL) finds it here and releases it, as no
    # ``finally`` of the routine holds it yet. A signal can still land between ``acquire``
    # returning and the append.
    unsent: list[threading.Lock] = []
    try:
        while True:
            unsent.clear()
            effect = _resume(routine, answer, failure)
            answer, failure = None, None
            try:
                answer = _perform_sync(http, state, effect, unsent)
            except Exception as exc:
                failure = exc
    except StopIteration as stop:
        return cast("_T", stop.value)
    except BaseException:
        for held in unsent:
            held.release()
        routine.close()
        raise


async def run_async(state: ClientState, routine: Routine[_T]) -> _T:
    """Run ``routine`` to its result, awaiting each effect in the calling task.

    Args:
        state: The client's state, on an ``httpx2.AsyncClient``.
        routine: The routine to run.

    Returns:
        The routine's result.

    Raises:
        TypeError: The state is on an ``httpx2.Client``; the routine doesn't start.
    """
    http = async_http(state)
    answer: object = None
    failure: Exception | None = None
    try:
        while True:
            effect = _resume(routine, answer, failure)
            answer, failure = None, None
            try:
                answer = await _perform_async(http, state, effect)
            except Exception as exc:
                failure = exc
    except StopIteration as stop:
        return cast("_T", stop.value)
    except BaseException:
        routine.close()
        raise
