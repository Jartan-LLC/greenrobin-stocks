"""An interrupt during a stream's upgrade ends its attempt once and leaves no connection open.

Each upgrade attempt counts as in flight on the client's state until its connection is held
or the attempt ends without one, and the client's close waits until none is. A
``KeyboardInterrupt`` raised by a ``sys.settrace`` line hook at each line the attempt runs,
from the opening's ``begin_upgrade`` call through the end of its ``finally``, the owner's
hold and the state's accounting methods included, must leave no attempt in flight, so a
later ``Client.close()`` returns, and no open stream recorded.

Each line is interrupted where the opening first reaches it, as the connection close's
interrupt test does. A ``with`` line is reached again as the block ends, before CPython
calls the lock's ``__exit__``; an interrupt there leaves any ``with``-held lock held, in
this code or any other, so no accounting could survive it.

The driver records the 101 connection among the client's open streams as the open effect
returns it; it then passes through the driver's resume and up the opening routine before the
owner holds it. An interrupt before the driver records it, inside the open routine or on its
way back, is not covered, and no case interrupts there. An interrupt at each step of the
covered stretch, a ``KeyboardInterrupt`` on ``Client`` and also a cancellation on
``AsyncClient``, raised by a ``sys.settrace`` opcode hook at each opcode the package's frames
run there (the state's lock-held accounting, whose lines the first case interrupts,
excepted), must propagate as raised and leave the connection to the client's close, which
ends it: stopped, and its reader done, so on ``Client`` the reader thread, which isn't a
daemon, can't keep the process from exiting. A ``Client.close()`` started as the interrupt
lands, at any step, ends it too, also one the opening's own end of the attempt wakes before
the interrupt reaches the driver. No case closes a connection itself.

The opcode-hook cases run in a child process of the suite's interpreter, outside any tracer:
CPython 3.12 can crash with a segmentation fault running that hook while coverage traces the
process, as ``make test`` and CI do.
"""

import asyncio
import contextlib
import dis
import functools
import gc
import inspect
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Generator
from pathlib import Path
from types import CodeType, FrameType
from typing import Any, cast

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient
from greenrobin_stocks._core import AsyncConnection, Connection, SyncConnection, drivers
from greenrobin_stocks._core.state import ClientStateOn, new_sync_state, sync_http
from greenrobin_stocks._streaming import opening
from greenrobin_stocks._streaming.owner import StreamOwner
from tests.conftest import HttpMock
from tests.streaming import messages
from tests.streaming.conftest import LIMIT, Subscriber, new_subscriber

pytestmark = pytest.mark.unit

Tracer = Any


def _nested_code(function: Any, name: str) -> CodeType:
    return next(
        const
        for const in function.__code__.co_consts
        if isinstance(const, CodeType) and const.co_name == name
    )


_OPEN_BUILT = _nested_code(opening.upgrade, "open_built")
_STATE = ClientStateOn[httpx2.Client]
_ACCOUNTING = frozenset(
    {
        _OPEN_BUILT,
        StreamOwner.hold.__code__,
        _STATE.begin_upgrade.__code__,
        _STATE.add_stream.__code__,
        _STATE.end_upgrade.__code__,
        _STATE._end_upgrade.__code__,
    }
)


def _line_of(function: Any, name: str, text: str) -> tuple[str, int]:
    lines, start = inspect.getsourcelines(function)
    index = next(i for i, line in enumerate(lines) if text in line)
    return name, start + index


def _begin_line() -> tuple[str, int]:
    return _line_of(opening.upgrade, _OPEN_BUILT.co_name, "state.begin_upgrade(")


def _prepared(kind: str = "Client") -> Subscriber:
    subscriber = new_subscriber(kind, HttpMock())
    subscriber.prepare()
    return subscriber


def _subscribe_traced(subscriber: Subscriber, local: Tracer) -> None:
    previous = sys.gettrace()
    sys.settrace(lambda frame, _event, _arg: local if frame.f_code in _ACCOUNTING else None)
    try:
        subscriber.subscribe()
    finally:
        sys.settrace(previous)


def _accounting_lines() -> list[tuple[str, int]]:
    """Each line of the accounting a successful opening runs from its begin, once, in order."""
    seen: list[tuple[str, int]] = []

    def local(frame: FrameType, event: str, _arg: object) -> Tracer:
        if event == "line":
            seen.append((frame.f_code.co_name, frame.f_lineno))
        return local

    subscriber = _prepared()
    try:
        _subscribe_traced(subscriber, local)
    finally:
        subscriber.finish()
    return list(dict.fromkeys(seen[seen.index(_begin_line()) :]))


def _interrupt_at(
    line: tuple[str, int], interrupt: KeyboardInterrupt, fired: list[tuple[str, int]]
) -> Tracer:
    """A line hook raising ``interrupt`` once, where ``line`` is first reached."""

    def local(frame: FrameType, event: str, _arg: object) -> Tracer:
        here = (frame.f_code.co_name, frame.f_lineno)
        if event == "line" and here == line and not fired:
            fired.append(here)
            raise interrupt
        return local

    return local


def _close_returns(subscriber: Subscriber) -> bool:
    closer = threading.Thread(target=subscriber.client.close, daemon=True)
    closer.start()
    closer.join(LIMIT)
    return not closer.is_alive()


def test_an_interrupt_at_any_line_of_an_upgrade_attempt_ends_it_once_and_the_close_returns():
    # GIVEN the lines a successful opening runs, from its begin_upgrade call on
    lines = _accounting_lines()
    assert len(lines) > 1, "the line hook saw no accounting line"

    for line in lines:
        subscriber = _prepared()
        interrupt = KeyboardInterrupt()
        fired: list[tuple[str, int]] = []

        try:
            # WHEN the interrupt lands where the opening first reaches that line
            with pytest.raises(KeyboardInterrupt) as raised:
                _subscribe_traced(subscriber, _interrupt_at(line, interrupt, fired))

            # THEN it propagates as raised, no attempt is in flight, and the close returns
            # with no open stream recorded
            state = subscriber.state
            assert fired == [line], f"line {line}: the injection never fired"
            assert raised.value is interrupt, f"line {line}"
            assert not state._upgrades, f"line {line}: an upgrade left in flight"
            assert _close_returns(subscriber), f"line {line}: Client.close() never returned"
            assert state.open_streams() == (), f"line {line}"
        finally:
            subscriber.finish()


def _waiting(thread: threading.Thread) -> bool:
    frame = sys._current_frames().get(cast("int", thread.ident))
    while frame is not None:
        if frame.f_code is threading.Condition.wait.__code__:
            return True
        frame = frame.f_back
    return False


def test_an_end_after_an_interrupt_cut_the_wake_short_still_wakes_a_waiting_close():
    # GIVEN an attempt in flight and a close's wait blocked on it
    state = new_sync_state(None)
    attempt = object()
    assert state.begin_upgrade(attempt)
    waiter = threading.Thread(target=state.wait_no_upgrades, daemon=True)
    waiter.start()
    deadline = time.monotonic() + LIMIT
    while not _waiting(waiter):
        assert time.monotonic() < deadline, "the wait never began"
        time.sleep(0.001)
    wake = _line_of(_STATE._end_upgrade, "_end_upgrade", "notify_all()")
    interrupt = KeyboardInterrupt()

    def local(frame: FrameType, event: str, _arg: object) -> Tracer:
        if event == "line" and (frame.f_code.co_name, frame.f_lineno) == wake:
            raise interrupt
        return local

    previous = sys.gettrace()
    sys.settrace(lambda frame, _event, _arg: local if frame.f_code in _ACCOUNTING else None)
    try:
        # WHEN the hold's end is interrupted after it ended the attempt, before the wake
        with pytest.raises(KeyboardInterrupt) as raised:
            state.add_stream(cast("Connection", object()), attempt)
    finally:
        sys.settrace(previous)
    assert raised.value is interrupt
    assert not state._upgrades
    try:
        # THEN the opening's own end, finding the attempt ended, still wakes the wait
        state.end_upgrade(attempt)
        waiter.join(LIMIT)
        assert not waiter.is_alive(), "the waiting close was never woken"
    finally:
        sync_http(state).close()


_PACKAGE = str(Path(greenrobin_stocks.__file__).parent)
_STATE_FILE = inspect.getfile(ClientStateOn)
_CONSTRUCTORS = frozenset({SyncConnection.__init__.__code__, AsyncConnection.__init__.__code__})
_DRIVERS = frozenset({drivers.run_sync.__code__, drivers.run_async.__code__})

# A step of the window: the code's qualified name and the opcode's offset in it.
Step = tuple[str, int]

# RESUME's argument, masked: where the frame resumes; from here on, after a ``yield from`` or
# an ``await``.
_RESUME_WHERE = 3
_AFTER_YIELD_FROM = 2


@functools.cache
def _delegating_resume(code: CodeType) -> frozenset[int]:
    """The offsets at which a frame resumes delegating to the generator it yields from.

    CPython delivers no signal there, and a cancellation is thrown into the innermost
    ``await``, so no real interrupt lands at one; one a trace raises there would leave the
    inner generator suspended, its ``finally`` not run until it is collected.
    """
    return frozenset(
        instruction.offset
        for instruction in dis.get_instructions(code)
        if instruction.opname in {"SEND", "JUMP_BACKWARD_NO_INTERRUPT"}
        or (
            instruction.opname == "RESUME"
            and cast("int", instruction.arg) & _RESUME_WHERE >= _AFTER_YIELD_FROM
        )
    )


class _Window:
    """A trace of one opening's hand-over, from the driver holding the connection to the hold.

    It records the connection built, then each opcode the package's frames run from the
    first one at which the driver's ``answer`` is that connection to the hold's end, the
    state's lock-held accounting and each delegating resume excepted; given an interrupt, it
    calls ``before`` and raises it at the ``at``-th opcode instead.
    """

    def __init__(
        self,
        interrupt: BaseException | None = None,
        at: int = -1,
        before: Callable[[], None] = lambda: None,
    ) -> None:
        self.steps: list[Step] = []
        self.fired: list[Step] = []
        self.connection: Connection | None = None
        self._interrupt = interrupt
        self._at = at
        self._before = before
        self._handed = False
        self._held = False

    def trace(self, frame: FrameType, _event: str, _arg: object) -> Tracer:
        code = frame.f_code
        if code in _CONSTRUCTORS:
            return self._built
        if not code.co_filename.startswith(_PACKAGE) or code.co_filename == _STATE_FILE:
            return None
        # From 3.13, a frame's opcode events start at once only with ``f_trace`` set first.
        frame.f_trace = self._step
        frame.f_trace_opcodes = True
        return self._step

    def _built(self, frame: FrameType, event: str, _arg: object) -> Tracer:
        if event == "return":
            self.connection = cast("Connection", frame.f_locals["self"])
        return self._built

    def _step(self, frame: FrameType, event: str, _arg: object) -> Tracer:
        if self.connection is None or self._held or self.fired:
            return self._step
        if not self._handed:
            if event != "opcode" or frame.f_code not in _DRIVERS:
                return self._step
            if frame.f_locals.get("answer") is not self.connection:
                return self._step
            self._handed = True
        if event == "return" and frame.f_code is StreamOwner.hold.__code__:
            self._held = True
        elif event == "opcode" and frame.f_lasti not in _delegating_resume(frame.f_code):
            step = (frame.f_code.co_qualname, frame.f_lasti)
            if len(self.steps) == self._at and self._interrupt is not None:
                self.fired.append(step)
                self._before()
                raise self._interrupt
            self.steps.append(step)
        return self._step


@contextlib.contextmanager
def _traced(window: _Window) -> Generator[None, None, None]:
    previous = sys.gettrace()
    # CPython 3.12 sends "opcode" events only under a ``sys.settrace`` made after some frame
    # has set ``f_trace_opcodes``.
    here = sys._getframe()
    here.f_trace_opcodes = True
    here.f_trace_opcodes = False
    # A collection due inside the window would run a finalizer, such as an earlier step's
    # client's ``__del__``, in traced package frames: its opcodes would count as steps and
    # take the interrupt, which CPython ignores in a finalizer.
    collecting = gc.isenabled()
    gc.disable()
    sys.settrace(window.trace)
    try:
        yield
    finally:
        sys.settrace(previous)
        if collecting:
            gc.enable()


def _open_then_close_client(subscriber: Subscriber, window: _Window) -> BaseException | None:
    """Open a stream under ``window``'s trace, then close the client; what the opening raised."""
    client = subscriber.client
    if isinstance(client, AsyncClient):

        async def attempt() -> BaseException | None:
            raised: BaseException | None = None
            try:
                with _traced(window):
                    subscriber.quotes = await client.stream_quotes(messages.SYMBOLS)
            except BaseException as exc:
                raised = exc
            await asyncio.wait_for(client.close(), LIMIT)
            return raised

        return subscriber.run(attempt())
    raised: BaseException | None = None
    try:
        with _traced(window):
            subscriber.quotes = client.stream_quotes(messages.SYMBOLS)
    except BaseException as exc:
        raised = exc
    assert _close_returns(subscriber), "Client.close() never returned"
    return raised


def _window_steps(kind: str) -> list[Step]:
    """Each opcode step of a successful opening's hand-over, in order."""
    subscriber = _prepared(kind)
    window = _Window()
    try:
        assert _open_then_close_client(subscriber, window) is None
    finally:
        subscriber.finish()
    return window.steps


ROOT = Path(__file__).resolve().parents[2]

# A failing case can leave a connection's reader, which isn't a daemon, in recv: the child
# reports the failure and leaves without waiting for it.
_CHILD = """
import os, sys, traceback
assert sys.gettrace() is None and "coverage" not in sys.modules, "the child runs traced"
from tests.streaming import test_upgrade_interrupts as cases
try:
    getattr(cases, sys.argv[1])(*sys.argv[2:])
except BaseException:
    traceback.print_exc()
    sys.stderr.flush()
    os._exit(1)
"""

# With either set, coverage's startup hook would trace the child too.
_COVERAGE_STARTUP = frozenset({"COVERAGE_PROCESS_START", "COVERAGE_PROCESS_CONFIG"})


def _in_child(case: Callable[..., None], *args: str) -> None:
    """Run ``case(*args)`` in a child process no tracer runs in; fail as it fails."""
    env = {name: value for name, value in os.environ.items() if name not in _COVERAGE_STARTUP}
    done = subprocess.run(  # noqa: S603 -- the interpreter running this suite, on a fixed script
        [sys.executable, "-c", _CHILD, case.__name__, *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, f"the child exited {done.returncode}:\n{done.stderr}"


def _reader_done(connection: Connection) -> bool:
    """Whether the connection's reader has ended: httpx2's thread, or the holder task."""
    if isinstance(connection, SyncConnection):
        return not connection._session._background_receive_task.is_alive()
    return connection._holder.done()


_INTERRUPTS: dict[str, type[BaseException]] = {
    "KeyboardInterrupt": KeyboardInterrupt,
    "CancelledError": asyncio.CancelledError,
}


def _interrupt_each_window_step(kind: str, interrupt_name: str) -> None:
    """The window case for ``kind`` and the interrupt named, run in a child process."""
    interrupt_type = _INTERRUPTS[interrupt_name]
    # GIVEN the opcode steps a successful opening runs from the driver holding the connection
    # to the hold's end
    steps = _window_steps(kind)
    assert len(steps) > 1, "the trace saw no step of the window"

    for at, step in enumerate(steps):
        subscriber = _prepared(kind)
        interrupt = interrupt_type()
        window = _Window(interrupt, at)
        try:
            # WHEN the interrupt lands at that step, then the client is closed
            raised = _open_then_close_client(subscriber, window)

            # THEN it propagated as raised, and the connection is ended: stopped, its reader done
            assert window.fired == [step], f"step {at} {step}: the injection never fired"
            assert raised is interrupt, f"step {at} {step}"
            connection = window.connection
            assert connection is not None, f"step {at} {step}"
            assert connection.stopped, f"step {at} {step}: the connection is still open"
            assert _reader_done(connection), f"step {at} {step}: its reader is still running"
        finally:
            subscriber.finish()


@pytest.mark.parametrize(
    ("kind", "interrupt_type"),
    [
        pytest.param("Client", KeyboardInterrupt, id="Client-KeyboardInterrupt"),
        pytest.param("AsyncClient", KeyboardInterrupt, id="AsyncClient-KeyboardInterrupt"),
        pytest.param("AsyncClient", asyncio.CancelledError, id="AsyncClient-CancelledError"),
    ],
)
def test_an_interrupt_between_the_drivers_hand_over_and_the_hold_leaves_the_connection_ended(
    kind: str, interrupt_type: type[BaseException]
):
    _in_child(_interrupt_each_window_step, kind, interrupt_type.__name__)


def _close_waiting_at(at: int, step: Step) -> None:
    """Interrupt the opening at window step ``at`` with a ``Client`` close waiting on it."""
    # GIVEN a Client close on another thread, started as the interrupt lands: waiting on the
    # upgrade while it is in flight, and finishing as soon as the opening's end of the attempt
    # wakes it, or already done once the hold has ended the attempt
    subscriber = _prepared()
    state = subscriber.state
    closer = threading.Thread(target=subscriber.client.close, daemon=True)

    def close_waiting() -> None:
        closer.start()
        deadline = time.monotonic() + LIMIT
        while closer.is_alive() and not _waiting(closer):
            assert time.monotonic() < deadline, f"step {at} {step}: the close never began waiting"
            time.sleep(0.001)

    end_upgrade = state.end_upgrade

    def ended(attempt: object) -> None:
        end_upgrade(attempt)
        closer.join(LIMIT)

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(state, "end_upgrade", ended)
        interrupt = KeyboardInterrupt()
        window = _Window(interrupt, at, close_waiting)
        try:
            # WHEN the interrupt lands
            with pytest.raises(KeyboardInterrupt) as raised, _traced(window):
                subscriber.client.stream_quotes(messages.SYMBOLS)

            # THEN that close, woken by the attempt's end, ended the connection, and no
            # closed connection is left recorded as open
            assert window.fired == [step], f"step {at} {step}: the injection never fired"
            assert raised.value is interrupt, f"step {at} {step}"
            assert not closer.is_alive(), f"step {at} {step}: Client.close() never returned"
            connection = window.connection
            assert connection is not None, f"step {at} {step}"
            assert connection.stopped, f"step {at} {step}: the waiting close missed the connection"
            assert _reader_done(connection), f"step {at} {step}: its reader is still running"
            assert state.open_streams() == (), f"step {at} {step}"
        finally:
            subscriber.finish()


def _interrupt_each_window_step_with_a_close_waiting() -> None:
    """The waiting-close case at each step of the window, run in a child process."""
    steps = _window_steps("Client")
    assert len(steps) > 1, "the trace saw no step of the window"
    for at, step in enumerate(steps):
        _close_waiting_at(at, step)


def test_a_client_close_waiting_on_the_upgrade_ends_a_connection_an_interrupt_left_unheld():
    _in_child(_interrupt_each_window_step_with_a_close_waiting)
