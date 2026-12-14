"""An interrupt at a driver's hand-over: the untaken connection goes to the client's close.

At an early end a driver first hands the connection an open effect returned, if the routine
may not have taken it yet, to the client's close, then closes the routine and, on ``Client``,
frees the named locks its ledger still holds. The first tests interrupt the run just as the
driver resumes the routine with that connection, by patching ``drivers._resume``: a
``KeyboardInterrupt`` on ``Client``, a cancellation on ``AsyncClient``. The others make
``drivers._hand_over`` itself raise a second Ctrl-C. Both patch with ``monkeypatch`` rather
than a trace, so they run under coverage on every supported Python. The raised exception is
kept alive, as a REPL keeps ``sys.last_exc``, so the run's frame, and the named lock its
ledger holds, stay alive too.
"""

import asyncio
from collections.abc import Callable

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import (
    AsyncConnection,
    ClientState,
    Connection,
    Effect,
    Routine,
    SyncConnection,
    drivers,
    lock,
    new_async_state,
    new_sync_state,
    open_connection,
    run_async,
    run_sync,
    send,
)
from tests.harness import ScriptedStream, build_client

pytestmark = pytest.mark.unit

URL = "https://api.example.test/things/"
STREAM_URL = "wss://stream.example.test/feed/"
# A failing case's own limit on waiting for a reader to end, never reached when it passes.
LIMIT = 10.0


def interrupt(_: httpx2.Request) -> httpx2.Response:
    raise KeyboardInterrupt("first")


def interrupt_again(_state: ClientState, _answer: object) -> None:
    raise KeyboardInterrupt("second")


def refuse(request: httpx2.Request) -> httpx2.Response:
    raise AssertionError(f"only the opening is sent: {request.url}")


class Interrupted:
    """A routine taking a named lock before its ``try``, then sending; records its finally."""

    def __init__(self, state: ClientState, name: str | None) -> None:
        self.finished: list[str] = []
        self.routine = self._run(state, name)

    def _run(self, state: ClientState, name: str | None) -> Routine[None]:
        if name is not None:
            # Released by nothing in the routine: only the driver's ledger frees it.
            yield from lock(name)
        try:
            yield from send(state.http.build_request("GET", URL))
        finally:
            self.finished.append("finally ran")


class Opening:
    """A routine taking a named lock before its ``try``, then opening; records its finally."""

    def __init__(self, state: ClientState, name: str | None) -> None:
        self.finished: list[str] = []
        self.routine = self._run(state, name)

    def _run(self, state: ClientState, name: str | None) -> Routine[None]:
        if name is not None:
            yield from lock(name)
        try:
            yield from open_connection(state.http.build_request("GET", STREAM_URL), ("bearer",))
            msg = "the interrupt lands before the routine takes the connection"
            raise AssertionError(msg)
        finally:
            self.finished.append("finally ran")


ResumeType = Callable[[Routine[object], object, Exception | None], Effect]


def interrupt_the_hand_over(
    monkeypatch: pytest.MonkeyPatch, interruption: BaseException
) -> list[Connection]:
    """Raise ``interruption`` as the driver resumes a routine with a connection; list each."""
    handed: list[Connection] = []
    resume: ResumeType = drivers._resume

    def interrupted(routine: Routine[object], answer: object, failure: Exception | None) -> Effect:
        if isinstance(answer, SyncConnection | AsyncConnection):
            handed.append(answer)
            raise interruption
        return resume(routine, answer, failure)

    monkeypatch.setattr(drivers, "_resume", interrupted)
    return handed


def reader_done(connection: Connection) -> bool:
    """Whether the connection's reader has ended: httpx2's thread, or the holder task."""
    if isinstance(connection, SyncConnection):
        receiver = connection._session._background_receive_task
        receiver.join(LIMIT)
        return not receiver.is_alive()
    return connection._holder.done()


def test_an_interrupt_as_the_sync_driver_hands_over_a_connection_leaves_it_to_the_clients_close(
    monkeypatch: pytest.MonkeyPatch,
):
    # GIVEN a Client run holding a named lock, interrupted just as its driver resumes the
    # routine with the connection its open effect returned
    name = "hand-over-interrupts-open-sync"
    named = drivers._thread_lock(name)
    client = build_client(Client, handler=refuse, stream=ScriptedStream())
    state = client._state
    run = Opening(state, name)
    interruption = KeyboardInterrupt("at the hand-over")
    handed = interrupt_the_hand_over(monkeypatch, interruption)
    try:
        # WHEN the run ends
        with pytest.raises(KeyboardInterrupt) as raised:
            run_sync(state, run.routine)

        # THEN the interrupt propagates, the routine closed, the lock is free, and the
        # connection is among the client's open streams, which its close ends
        assert raised.value is interruption
        [connection] = handed
        assert run.finished == ["finally ran"]
        assert not named.locked()
        assert state.open_streams() == (connection,)
        client.close()
        assert connection.stopped
        assert reader_done(connection)
        assert state.open_streams() == ()
    finally:
        # Ends a connection a failing case left open, whose reader isn't a daemon.
        for connection in handed:
            assert isinstance(connection, SyncConnection)
            connection.close(1000, "")
        drivers.sync_http(state).close()


def test_a_cancellation_as_the_async_driver_hands_over_a_connection_leaves_it_to_the_clients_close(
    monkeypatch: pytest.MonkeyPatch,
):
    # GIVEN an AsyncClient run cancelled just as its driver resumes the routine with the
    # connection its open effect returned
    client = build_client(AsyncClient, handler=refuse, stream=ScriptedStream())
    state = client._state
    run = Opening(state, None)
    interruption = asyncio.CancelledError("at the hand-over")
    handed = interrupt_the_hand_over(monkeypatch, interruption)

    async def main() -> None:
        try:
            # WHEN the run ends
            with pytest.raises(asyncio.CancelledError) as raised:
                await run_async(state, run.routine)

            # THEN the cancellation propagates, the routine closed, and the connection is
            # among the client's open streams, which its close ends
            assert raised.value is interruption
            [connection] = handed
            assert run.finished == ["finally ran"]
            assert state.open_streams() == (connection,)
            await client.close()
            assert connection.stopped
            assert reader_done(connection)
            assert state.open_streams() == ()
        finally:
            for connection in handed:
                assert isinstance(connection, AsyncConnection)
                await connection.close(1000, "")
            await drivers.async_http(state).aclose()

    asyncio.run(main())


def take_and_release(name: str) -> Routine[None]:
    handle = yield from lock(name)
    handle.release()


def test_a_second_interrupt_in_the_sync_hand_over_still_closes_the_routine_and_frees_its_lock(
    monkeypatch: pytest.MonkeyPatch,
):
    name = "hand-over-interrupts-sync"
    named = drivers._thread_lock(name)
    state = new_sync_state(httpx2.Client(transport=httpx2.MockTransport(interrupt)))
    run = Interrupted(state, name)
    monkeypatch.setattr(drivers, "_hand_over", interrupt_again)

    with pytest.raises(KeyboardInterrupt, match="second") as raised:
        run_sync(state, run.routine)

    assert raised.value.__context__ is not None
    assert run.finished == ["finally ran"]
    assert not named.locked()
    run_sync(state, take_and_release(name))
    assert not named.locked()


def test_a_second_interrupt_in_the_async_hand_over_still_closes_the_routine(
    monkeypatch: pytest.MonkeyPatch,
):
    state = new_async_state(httpx2.AsyncClient(transport=httpx2.MockTransport(interrupt)))
    run = Interrupted(state, None)
    monkeypatch.setattr(drivers, "_hand_over", interrupt_again)

    async def main() -> pytest.ExceptionInfo[KeyboardInterrupt]:
        with pytest.raises(KeyboardInterrupt, match="second") as raised:
            await run_async(state, run.routine)
        return raised

    raised = asyncio.run(main())

    assert raised.value.__context__ is not None
    assert run.finished == ["finally ran"]
