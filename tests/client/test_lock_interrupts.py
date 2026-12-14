"""The sync driver's named lock, freed whenever an interrupt or a failure ends the run early.

A ``KeyboardInterrupt`` (Ctrl-C) lands at a bytecode boundary. The trace tests raise one at
each boundary where the named lock is held and no ``finally`` of the routine holds it yet:
right after the driver acquires it, and right after the routine receives its handle. Each
keeps a strong reference to the lock, so a lock left held fails an assertion here
rather than hanging the next call.
"""

import sys
from collections.abc import Iterator
from pathlib import Path
from types import FrameType
from typing import Any

import httpx2
import pytest

from greenrobin_stocks._core import (
    ClientState,
    Routine,
    blocking,
    drivers,
    effects,
    lock,
    new_sync_state,
    run_sync,
)
from greenrobin_stocks._sessions import locking

pytestmark = pytest.mark.unit

Tracer = Any


def refuse(request: httpx2.Request) -> httpx2.Response:
    raise AssertionError(f"nothing is sent here: {request.url}")


@pytest.fixture
def state() -> Iterator[ClientState]:
    with httpx2.Client(transport=httpx2.MockTransport(refuse)) as http:
        yield new_sync_state(http)


def take_and_release(path: Path) -> Routine[None]:
    handle = yield from locking.locked(path)
    handle.release()


def run_traced(state: ClientState, routine: Routine[None], trace: Tracer) -> None:
    previous = sys.gettrace()
    # CPython 3.12 sends "opcode" events only under a ``sys.settrace`` made after some frame
    # has set ``f_trace_opcodes``; a trace setting it in its "call" event alone gets none.
    here = sys._getframe()
    here.f_trace_opcodes = True
    here.f_trace_opcodes = False
    sys.settrace(trace)
    try:
        run_sync(state, routine)
    finally:
        sys.settrace(previous)


def test_an_interrupt_right_after_the_driver_acquires_the_named_lock_leaves_it_free(
    state: ClientState, tmp_path: Path
):
    path = tmp_path / "robinhood.session.json"
    named = drivers._thread_lock(locking.lock_name(path))
    fired: list[str] = []

    def in_perform(_frame: FrameType, event: str, _arg: object) -> Tracer:
        if event == "opcode" and named.locked() and not fired:
            fired.append("after acquire")
            raise KeyboardInterrupt
        return in_perform

    def trace(frame: FrameType, _event: str, _arg: object) -> Tracer:
        if frame.f_code is not drivers._perform_sync.__code__:
            return None
        # From 3.13, setting ``f_trace_opcodes`` on a frame not yet traced starts opcode
        # events only from the code's next call on; with ``f_trace`` set first, from here.
        frame.f_trace = in_perform
        frame.f_trace_opcodes = True
        return in_perform

    with pytest.raises(KeyboardInterrupt):
        run_traced(state, take_and_release(path), trace)

    assert fired == ["after acquire"]
    assert not named.locked()
    run_sync(state, take_and_release(path))
    assert not named.locked()


def test_an_interrupt_right_after_the_routine_receives_the_named_lock_leaves_it_free(
    state: ClientState, tmp_path: Path
):
    path = tmp_path / "robinhood.session.json"
    named = drivers._thread_lock(locking.lock_name(path))
    fired: list[str] = []

    # ``lock`` binds the handle, then returns it to ``locked``, whose ``try`` comes after.
    def in_lock(frame: FrameType, event: str, _arg: object) -> Tracer:
        if event == "line" and frame.f_locals.get("handle") is not None and not fired:
            fired.append("after hand-over")
            raise KeyboardInterrupt
        return in_lock

    def trace(frame: FrameType, _event: str, _arg: object) -> Tracer:
        return in_lock if frame.f_code is effects.lock.__code__ else None

    with pytest.raises(KeyboardInterrupt):
        run_traced(state, take_and_release(path), trace)

    assert fired == ["after hand-over"]
    assert not named.locked()
    run_sync(state, take_and_release(path))
    assert not named.locked()


def test_a_routine_failing_before_its_try_leaves_the_named_lock_free(state: ClientState):
    name = "lock-interrupts-failure"
    named = drivers._thread_lock(name)

    def routine() -> Routine[None]:
        yield from lock(name)
        raise ValueError("failed before its try")

    with pytest.raises(ValueError, match="failed before its try"):
        run_sync(state, routine())

    assert not named.locked()


def test_a_second_interrupt_as_the_driver_closes_the_routine_leaves_the_named_lock_free(
    state: ClientState,
):
    name = "lock-interrupts-second"
    named = drivers._thread_lock(name)

    def interrupt() -> None:
        raise KeyboardInterrupt("first")

    def routine() -> Routine[None]:
        # Released by nothing in the routine: only the driver's ledger frees it.
        yield from lock(name)
        try:
            yield from blocking(interrupt)
        finally:
            raise KeyboardInterrupt("second")

    with pytest.raises(KeyboardInterrupt, match="second"):
        run_sync(state, routine())

    assert not named.locked()
