"""The two drivers: each runs a routine to its result, answering its effects.

``run_sync`` performs each effect blocking, in the calling thread; ``run_async`` awaits it in
the calling task, so a context variable the routine sets around a send is seen during it.

Each driver runs its routine inside a decode scope (``_core.decode_scope``), closed however the
run ends, so an answer's exact numbers are paired for that call only.

A connection effect is performed on a connection of the driver's own kind:
``SyncConnection`` blocking in the calling thread, ``AsyncConnection`` awaited in the calling
task. A routine whose results arrive over time runs one step per routine on the same
driver: an opening routine returns the connection, and each later routine waits for, sends
or closes on it, while the caller holds the connection between steps (``_core`` states it).

Failures: an ``Exception`` raised while performing an effect is thrown into the routine at
its ``yield`` from outside any handler of the driver, so the driver adds no ``__context__`` or
``__cause__``; the routine's own exception reaches the caller unchanged. Any other
``BaseException`` (cancellation, ``KeyboardInterrupt``) closes the routine, so its
``finally`` blocks run and its locks are released, and propagates. Whatever ends a sync run
early, ``run_sync`` then releases each named lock the routine took and never released, so an
interrupt or a failure before the routine's ``try`` leaves no lock held. Either driver
records a connection an open effect returns among the client's open streams before the
routine resumes with it, so whatever ends the run after that, the client's close ends it.
That is best effort, as asyncio's and httpcore's cleanup is: an interrupt inside the
connection's construction, or after it and before the driver records it, leaves it
unrecorded, so the client's close doesn't end it. A worker thread
can't be stopped, so a task cancelled during a blocking call waits for the call to end
first: the routine's locks stay held while it runs.
"""

import asyncio
import contextlib
import contextvars
import itertools
import threading
import weakref
from collections.abc import Callable
from typing import TypedDict, TypeVar, cast

import httpx2

from greenrobin_stocks._core.connection import (
    AsyncConnection,
    Connection,
    SyncConnection,
    open_async,
    open_sync,
)
from greenrobin_stocks._core.decode_scope import decode_scope
from greenrobin_stocks._core.effects import (
    BlockingEffect,
    CloseEffect,
    Effect,
    LockEffect,
    MessageEffect,
    OpenEffect,
    ReceiveEffect,
    Routine,
    SendEffect,
    WaitEffect,
)
from greenrobin_stocks._core.errors import REPORT_BUG
from greenrobin_stocks._core.state import ClientState, async_http, sync_http

_T = TypeVar("_T")

# One lock per name, and per loop for asyncio locks, held weakly: a name's entry goes once
# no routine holds or awaits its lock, so names without bound (a lock per client) don't
# grow the registry. A holder or waiter keeps the lock alive, so all of them share one.
# A contended asyncio lock refers to its loop, so the per-loop locks are held weakly too;
# held strongly, one would keep its loop's entry, and the loop, alive.
_registry_lock = threading.Lock()
_thread_locks: weakref.WeakValueDictionary[str, threading.Lock] = weakref.WeakValueDictionary()
_loop_locks: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, weakref.WeakValueDictionary[str, asyncio.Lock]
] = weakref.WeakKeyDictionary()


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
            locks = _loop_locks[loop] = weakref.WeakValueDictionary()
        found = locks.get(name)
        if found is None:
            found = locks[name] = asyncio.Lock()
        return found


def _sync_connection(connection: Connection) -> SyncConnection:
    if not isinstance(connection, SyncConnection):
        msg = f"the sync driver needs a connection a Client opened; {REPORT_BUG}"
        raise TypeError(msg)
    return connection


def _async_connection(connection: Connection) -> AsyncConnection:
    if not isinstance(connection, AsyncConnection):
        msg = f"the async driver needs a connection an AsyncClient opened; {REPORT_BUG}"
        raise TypeError(msg)
    return connection


class _SendOptions(TypedDict, total=False):
    follow_redirects: bool
    auth: None


class _Ledger:
    """The named thread locks a sync run holds, each until its handle or the run releases it."""

    def __init__(self) -> None:
        self._held: list[threading.Lock] = []

    def hold(self, name: str) -> "_ThreadLockHandle":
        """Acquire ``name``'s thread lock, waiting for it, and record it as held."""
        held = _thread_lock(name)
        # One C call acquires the lock and enters it here, so no bytecode, and no signal
        # handler raising Ctrl-C, runs between the two. An acquire that is interrupted raises
        # without acquiring and adds nothing.
        self._held.extend(itertools.compress((held,), iter(held.acquire, False)))
        return _ThreadLockHandle(held, self)

    def release(self, lock: threading.Lock) -> None:
        """Release ``lock`` if it is still recorded; the run may have released it already."""
        try:
            self._held.remove(lock)
        except ValueError:
            return
        lock.release()

    def release_all(self) -> None:
        """Release every lock still recorded, the latest first."""
        while self._held:
            self._held.pop().release()


class _ThreadLockHandle:
    """A named thread lock held for a routine, on its run's ledger until ``release``."""

    def __init__(self, lock: threading.Lock, ledger: _Ledger) -> None:
        self.lock = lock
        self._ledger = ledger
        self._released = False

    def release(self) -> None:
        # Once only: a second call would free a later hold of the same name in this run.
        if self._released:
            return
        self._released = True
        self._ledger.release(self.lock)


class _LoopLockHandle:
    """A named asyncio lock held for a routine until ``release``."""

    def __init__(self, lock: asyncio.Lock) -> None:
        self.lock = lock
        self._released = False

    def release(self) -> None:
        # Once only: an asyncio lock has no owner, so a second call would free another task's
        # hold of the same name.
        if self._released:
            return
        self._released = True
        self.lock.release()


def _send_options(follow_redirects: bool | None, client_auth: bool) -> _SendOptions:
    """A send's overrides of the httpx2 client's settings; one left out keeps the client's."""
    options: _SendOptions = {}
    if follow_redirects is not None:
        options["follow_redirects"] = follow_redirects
    if not client_auth:
        options["auth"] = None
    return options


def _perform_sync(
    http: httpx2.Client,
    state: ClientState,
    effect: Effect,
    ledger: _Ledger,
) -> object:
    match effect:
        case SendEffect(request, follow_redirects, client_auth):
            return http.send(request, **_send_options(follow_redirects, client_auth))
        case WaitEffect(seconds):
            state.clock.sleep(seconds)
            return None
        case BlockingEffect(call):
            return call()
        case LockEffect(name):
            return ledger.hold(name)
        case OpenEffect() | ReceiveEffect() | MessageEffect() | CloseEffect():
            return _connect_sync(http, state, effect)


def _connect_sync(
    http: httpx2.Client,
    state: ClientState,
    effect: OpenEffect | ReceiveEffect | MessageEffect | CloseEffect,
) -> object:
    match effect:
        case OpenEffect(request, subprotocols):
            return _recorded(state, open_sync(http, request, subprotocols))
        case ReceiveEffect(connection, seconds):
            return _sync_connection(connection).receive(seconds, state.clock)
        case MessageEffect(connection, message):
            _sync_connection(connection).send(message)
        case CloseEffect(connection, code, reason):
            _sync_connection(connection).close(code, reason)
    return None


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
        case SendEffect(request, follow_redirects, client_auth):
            return await http.send(request, **_send_options(follow_redirects, client_auth))
        case WaitEffect(seconds):
            await state.clock.asleep(seconds)
            return None
        case BlockingEffect(call):
            return await _blocking_to_its_end(call)
        case LockEffect(name):
            held = _loop_lock(name)
            await held.acquire()
            return _LoopLockHandle(held)
        case OpenEffect() | ReceiveEffect() | MessageEffect() | CloseEffect():
            return await _connect_async(http, state, effect)


async def _connect_async(
    http: httpx2.AsyncClient,
    state: ClientState,
    effect: OpenEffect | ReceiveEffect | MessageEffect | CloseEffect,
) -> object:
    match effect:
        case OpenEffect(request, subprotocols):
            return _recorded(state, await open_async(http, request, subprotocols))
        case ReceiveEffect(connection, seconds):
            return await _async_connection(connection).receive(seconds, state.clock)
        case MessageEffect(connection, message):
            await _async_connection(connection).send(message)
        case CloseEffect(connection, code, reason):
            await _async_connection(connection).close(code, reason)
    return None


def _recorded(state: ClientState, answer: object) -> object:
    # Before the routine resumes: an interrupt landing in the routine's frames runs its
    # ``finally`` first, which may end the upgrade attempt a client's close is waiting on, and
    # that close then ends only the connections already recorded.
    if isinstance(answer, Connection):
        state.keep_stream(answer)
    return answer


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
    # Every thread lock acquired for the routine stays here until the routine releases it
    # through its handle. An early end (Ctrl-C in a REPL, or a failure before the routine's
    # ``try``) can come before any ``finally`` of the routine holds a lock, so once closing
    # the routine has run its ``finally`` blocks, the driver releases what is still here.
    ledger = _Ledger()
    with decode_scope():
        try:
            while True:
                effect = _resume(routine, answer, failure)
                answer, failure = None, None
                try:
                    answer = _perform_sync(http, state, effect, ledger)
                except Exception as exc:
                    failure = exc
        except StopIteration as stop:
            return cast("_T", stop.value)
        except BaseException:
            # A second interrupt can land in the routine's close; the ledger still empties.
            try:
                routine.close()
            finally:
                ledger.release_all()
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
    with decode_scope():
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
