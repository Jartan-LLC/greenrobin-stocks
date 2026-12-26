"""The stream's owner: it holds the connection from the upgrade and closes it on any failure.

The interrupt matrix fails each step after the upgrade, on both clients: each handshake send
and wait of the opening, and each stream step (the wait, the keepalive send). Each fails at
the effect (the connection's own ``receive`` or ``send`` raises) and between effects (the
routine's own code raises, just before it yields the effect), with an ``Exception``, a
``KeyboardInterrupt`` (``Client``) or a cancellation (``AsyncClient``). Each case sees the
close frame 1000, no open stream left on the client's state, and the injected exception
itself raised. The steps before the upgrade open nothing.

The connection's close waits for one already running: a second close returns only
once the first has released the connection, also when an interrupt lands at any line of the
first close from the closing flag to the session close.
"""

import asyncio
import inspect
import signal
import sys
import threading
import time
from dataclasses import dataclass, field
from types import FrameType
from typing import Any, cast

import pytest

from greenrobin_stocks import AsyncClient
from greenrobin_stocks._core import AsyncConnection, Connection, Routine, SyncConnection
from greenrobin_stocks._streaming import opening, owner, streams
from greenrobin_stocks._streaming.owner import StreamOwner
from tests.conftest import HttpMock
from tests.streaming import messages
from tests.streaming.conftest import LIMIT, Subscriber, new_subscriber

pytestmark = pytest.mark.unit

Tracer = Any

# Each send and each receive of a successful opening, in order: three handshake steps send
# their messages, and two wait for a reply (``AUTHORIZED`` past ``UNAUTHORIZED`` and
# ``SETUP``, then ``CHANNEL_OPENED``).
OPENING_SENDS = 7
OPENING_RECEIVES = len(messages.HANDSHAKE)


class Injected(Exception):  # noqa: N818 -- the case's own failure, not an error the library names
    """The ``Exception`` a case injects."""


def failure_of(subscriber: Subscriber, interrupt: bool) -> BaseException:
    """A new failure: an ``Injected``, or the client kind's interrupt."""
    if not interrupt:
        return Injected("injected")
    return KeyboardInterrupt() if subscriber.kind == "Client" else asyncio.CancelledError()


@dataclass
class Injector:
    """Raises ``failure`` at the ``index``-th call of ``op`` (``"receive"`` or ``"send"``)."""

    failure: BaseException | None = None
    op: str = ""
    index: int = -1
    counts: dict[str, int] = field(default_factory=lambda: {"receive": 0, "send": 0})

    def arm(self, op: str, index: int, failure: BaseException) -> None:
        """Count from zero again, and raise ``failure`` at that call."""
        self.op, self.index, self.failure = op, index, failure
        self.counts = {"receive": 0, "send": 0}

    def check(self, op: str) -> None:
        """Count one call of ``op``; raise the armed failure if it is the one."""
        count = self.counts[op]
        self.counts[op] = count + 1
        if self.failure is not None and op == self.op and count == self.index:
            failure, self.failure = self.failure, None
            raise failure


def inject_at_effect(monkeypatch: pytest.MonkeyPatch, injector: Injector) -> None:
    """Make the connections' own ``receive`` and ``send`` raise when the injector says."""
    sync_receive, sync_send = SyncConnection.receive, SyncConnection.send
    async_receive, async_send = AsyncConnection.receive, AsyncConnection.send

    def sync_receive_checked(self: SyncConnection, *args: Any) -> Any:
        injector.check("receive")
        return sync_receive(self, *args)

    def sync_send_checked(self: SyncConnection, message: str) -> None:
        injector.check("send")
        sync_send(self, message)

    async def async_receive_checked(self: AsyncConnection, *args: Any) -> Any:
        injector.check("receive")
        return await async_receive(self, *args)

    async def async_send_checked(self: AsyncConnection, message: str) -> None:
        injector.check("send")
        await async_send(self, message)

    monkeypatch.setattr(SyncConnection, "receive", sync_receive_checked)
    monkeypatch.setattr(SyncConnection, "send", sync_send_checked)
    monkeypatch.setattr(AsyncConnection, "receive", async_receive_checked)
    monkeypatch.setattr(AsyncConnection, "send", async_send_checked)


def inject_between_effects(monkeypatch: pytest.MonkeyPatch, injector: Injector) -> None:
    """Make the routines' own code raise when the injector says, before yielding the effect."""
    receive_message, send_message = opening.receive_message, owner.send_message

    def receive(connection: Connection, seconds: float) -> Routine[Any]:
        injector.check("receive")
        return (yield from receive_message(connection, seconds))

    def send(connection: Connection, message: str) -> Routine[None]:
        injector.check("send")
        yield from send_message(connection, message)

    monkeypatch.setattr(opening, "receive_message", receive)
    monkeypatch.setattr(streams, "receive_message", receive)
    monkeypatch.setattr(owner, "send_message", send)


@pytest.fixture(params=["at the effect", "between effects"])
def injector(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Injector:
    """An injector failing a step at the effect, then between effects."""
    injector = Injector()
    if request.param == "at the effect":
        inject_at_effect(monkeypatch, injector)
    else:
        inject_between_effects(monkeypatch, injector)
    return injector


def raised_by_opening(subscriber: Subscriber) -> BaseException:
    """What ``stream_quotes`` raised; fails the case if it returned."""
    client = subscriber.client
    if isinstance(client, AsyncClient):

        async def attempt() -> BaseException:
            try:
                await client.stream_quotes(messages.SYMBOLS)
            except BaseException as exc:
                return exc
            raise AssertionError("the opening didn't fail")

        return subscriber.run(attempt())
    try:
        client.stream_quotes(messages.SYMBOLS)
    except BaseException as exc:
        return exc
    raise AssertionError("the opening didn't fail")


def raised_by_step(subscriber: Subscriber) -> BaseException:
    """What the stream's next step raised; fails the case if it gave an update or ended."""
    quotes = subscriber.quotes
    assert quotes is not None
    if isinstance(quotes, streams.AsyncQuoteStream):

        async def attempt() -> BaseException:
            try:
                await anext(quotes)
            except BaseException as exc:
                return exc
            raise AssertionError("the step didn't fail")

        return subscriber.run(attempt())
    try:
        next(quotes)
    except BaseException as exc:
        return exc
    raise AssertionError("the step didn't fail")


def assert_closed_and_forgotten(subscriber: Subscriber) -> None:
    assert subscriber.stream.client_close == (1000, "")
    assert subscriber.state.open_streams() == ()


def held_connection(subscriber: Subscriber) -> Connection:
    """The connection the subscriber's stream holds."""
    quotes = subscriber.quotes
    assert quotes is not None
    return quotes._feed.subscription.owner.connection


# The interrupt matrix: the opening


@pytest.mark.parametrize("interrupt", [False, True], ids=["Exception", "interrupt"])
@pytest.mark.parametrize("index", range(OPENING_SENDS))
def test_a_failed_handshake_send_closes_the_connection_and_raises_the_same_exception(
    subscriber: Subscriber, injector: Injector, index: int, interrupt: bool
):
    subscriber.prepare()
    failure = failure_of(subscriber, interrupt)
    injector.arm("send", index, failure)

    raised = raised_by_opening(subscriber)

    assert raised is failure
    assert_closed_and_forgotten(subscriber)


@pytest.mark.parametrize("interrupt", [False, True], ids=["Exception", "interrupt"])
@pytest.mark.parametrize("index", range(OPENING_RECEIVES))
def test_a_failed_handshake_wait_closes_the_connection_and_raises_the_same_exception(
    subscriber: Subscriber, injector: Injector, index: int, interrupt: bool
):
    subscriber.prepare()
    failure = failure_of(subscriber, interrupt)
    injector.arm("receive", index, failure)

    raised = raised_by_opening(subscriber)

    assert raised is failure
    assert_closed_and_forgotten(subscriber)


@pytest.mark.parametrize("interrupt", [False, True], ids=["Exception", "interrupt"])
def test_a_failure_before_the_upgrade_opens_nothing_and_raises_the_same_exception(
    subscriber: Subscriber, monkeypatch: pytest.MonkeyPatch, interrupt: bool
):
    subscriber.prepare()
    failure = failure_of(subscriber, interrupt)

    def read_stream_token(_state: object) -> Routine[str]:
        raise failure
        yield  # pragma: no cover -- makes this a routine

    monkeypatch.setattr(opening, "read_stream_token", read_stream_token)

    raised = raised_by_opening(subscriber)

    assert raised is failure
    assert subscriber.stream.openings == []
    assert subscriber.state.open_streams() == ()


def test_an_open_stream_is_recorded_on_its_clients_state_until_closed(subscriber: Subscriber):
    subscriber.prepare()
    subscriber.subscribe()

    assert subscriber.state.open_streams() == (held_connection(subscriber),)
    subscriber.close()
    assert_closed_and_forgotten(subscriber)


def test_the_send_matrix_covers_every_send_of_a_successful_opening(subscriber: Subscriber):
    subscriber.prepare()
    subscriber.subscribe()

    assert len(subscriber.stream.sent) == OPENING_SENDS
    subscriber.close()


# The interrupt matrix: the stream's steps


@pytest.mark.parametrize("interrupt", [False, True], ids=["Exception", "interrupt"])
def test_a_failed_wait_closes_the_connection_and_raises_the_same_exception(
    subscriber: Subscriber, injector: Injector, interrupt: bool
):
    subscriber.prepare()
    subscriber.subscribe()
    failure = failure_of(subscriber, interrupt)
    injector.arm("receive", 0, failure)

    raised = raised_by_step(subscriber)

    assert raised is failure
    assert_closed_and_forgotten(subscriber)
    assert subscriber.next_update() is None


@pytest.mark.parametrize("interrupt", [False, True], ids=["Exception", "interrupt"])
def test_a_failed_keepalive_send_closes_the_connection_and_raises_the_same_exception(
    subscriber: Subscriber, injector: Injector, interrupt: bool
):
    # GIVEN a silent stream on the fake clock: the first wait ends at the keepalive's time,
    # and the next one sends the keepalive
    subscriber.prepare()
    subscriber.subscribe()
    failure = failure_of(subscriber, interrupt)
    injector.arm("send", 0, failure)

    raised = raised_by_step(subscriber)

    assert raised is failure
    assert injector.counts["receive"] == 1
    assert_closed_and_forgotten(subscriber)
    assert subscriber.next_update() is None


# Real interrupts, as Ctrl-C and a task's cancellation deliver them


@pytest.mark.skipif(not hasattr(signal, "pthread_kill"), reason="needs POSIX signals")
def test_an_interrupt_during_a_pending_wait_closes_the_connection_and_propagates(
    sync_subscriber: Subscriber,
):
    if threading.current_thread() is not threading.main_thread():
        pytest.skip("a signal interrupts the main thread only")
    sync_subscriber.prepare()
    sync_subscriber.subscribe()
    clock = sync_subscriber.hold()
    main = threading.main_thread().ident
    assert main is not None
    rendezvous: list[bool] = []
    done = threading.Event()

    def interrupt() -> None:
        rendezvous.append(clock.entered.wait(LIMIT))
        # Not once the case has returned: the signal would land in a later test.
        if not done.is_set():
            signal.pthread_kill(main, signal.SIGINT)

    def raise_interrupt(signum: int, frame: FrameType | None) -> None:
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGINT, raise_interrupt)
    interrupter = threading.Thread(target=interrupt)
    try:
        interrupter.start()
        with pytest.raises(KeyboardInterrupt):
            next(sync_subscriber.sync_quotes())
    finally:
        done.set()
        interrupter.join(LIMIT)
        signal.signal(signal.SIGINT, previous)

    assert rendezvous == [True]
    assert_closed_and_forgotten(sync_subscriber)
    assert sync_subscriber.next_update() is None


def test_cancelling_the_awaiting_task_closes_the_connection_and_propagates(
    async_subscriber: Subscriber,
):
    async_subscriber.prepare()
    async_subscriber.subscribe()
    clock = async_subscriber.hold()
    quotes = async_subscriber.async_quotes()

    async def scenario() -> None:
        waiter = asyncio.ensure_future(anext(quotes))
        await clock.waiting()
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter

    async_subscriber.run(scenario())

    assert_closed_and_forgotten(async_subscriber)
    assert async_subscriber.next_update() is None


# The owner before it holds a connection, and the state's record


def test_an_owner_holding_nothing_closes_nothing_and_reraises_a_failure(
    subscriber: Subscriber,
):
    stream_owner = StreamOwner(subscriber.state)
    failure = Injected("before the upgrade")

    def failing() -> Routine[None]:
        raise failure
        yield  # pragma: no cover -- makes this a routine

    def run_failing() -> None:
        if subscriber.kind == "Client":
            stream_owner.run(failing())
        else:
            subscriber.run(stream_owner.arun(failing()))

    with pytest.raises(Injected) as excinfo:
        run_failing()

    assert excinfo.value is failure
    assert not stream_owner.closed
    with pytest.raises(RuntimeError) as unheld:
        _ = stream_owner.connection
    assert str(unheld.value) == (
        "the stream's opening holds no connection yet; this is a bug in greenrobin-stocks: "
        "report it at https://github.com/Jartan-LLC/greenrobin-stocks/issues"
    )
    stream_owner.stop()
    if subscriber.kind == "Client":
        stream_owner.close()
    else:
        subscriber.run(stream_owner.aclose())
    assert subscriber.stream.openings == []
    assert subscriber.state.open_streams() == ()


def test_the_state_records_open_streams_in_order_once_each_as_a_snapshot(
    subscriber: Subscriber,
):
    state = subscriber.state
    first, second, never = (cast("Connection", object()) for _ in range(3))

    # Each add ends the upgrade that opened its connection.
    for connection in (first, second, first):
        attempt = object()
        assert state.begin_upgrade(attempt)
        state.add_stream(connection, attempt)
    snapshot = state.open_streams()
    state.remove_stream(never)
    state.remove_stream(first)

    assert snapshot == (first, second)
    assert state.open_streams() == (second,)
    # Forgotten, so the client's collection finds no stream left open.
    state.remove_stream(second)


# A second close waits for the first to release the connection


def _parked(thread: threading.Thread) -> bool:
    """Whether ``thread`` is waiting on an event, or for a condition's lock."""
    frame = sys._current_frames().get(cast("int", thread.ident))
    waits = (threading.Event.wait.__code__, threading.Condition.__enter__.__code__)
    while frame is not None:
        if frame.f_code in waits:
            return True
        frame = frame.f_back
    return False


def _until(condition: Any) -> None:
    deadline = time.monotonic() + LIMIT
    while not condition():
        assert time.monotonic() < deadline, "the condition never held"
        time.sleep(0.001)


def test_a_second_close_from_another_thread_returns_once_the_first_released_the_connection(
    sync_subscriber: Subscriber, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a first close held inside the session's close, on an event the case controls
    sync_subscriber.prepare()
    sync_subscriber.subscribe()
    connection = cast("SyncConnection", held_connection(sync_subscriber))
    entered, go = threading.Event(), threading.Event()
    order: list[str] = []
    session_close, response_close = connection._session.close, connection._response.close

    # The session's exit closes it again, with no arguments.
    def held_close(code: int = 1000, reason: str = "") -> None:
        entered.set()
        assert go.wait(LIMIT)
        session_close(code, reason)

    def recorded_response_close() -> None:
        response_close()
        order.append("released")

    monkeypatch.setattr(connection._session, "close", held_close)
    monkeypatch.setattr(connection._response, "close", recorded_response_close)
    first = threading.Thread(target=connection.close, args=(1000, ""), daemon=True)
    first.start()
    assert entered.wait(LIMIT)

    # WHEN a second close starts in another thread
    second = threading.Thread(
        target=lambda: (connection.close(1000, ""), order.append("second returned")),
        daemon=True,
    )
    second.start()
    _until(lambda: _parked(second) or not second.is_alive())
    waited = list(order)
    go.set()
    first.join(LIMIT)
    second.join(LIMIT)

    # THEN it returned only after the first released the connection, sending no frame
    assert waited == []
    assert order == ["released", "second returned"]
    assert sync_subscriber.stream.client_close == (1000, "")


@pytest.mark.parametrize("first_ends", ["released", "cancelled"])
def test_a_second_close_from_another_task_returns_once_the_first_released_the_connection(
    async_subscriber: Subscriber, monkeypatch: pytest.MonkeyPatch, first_ends: str
):
    async_subscriber.prepare()
    async_subscriber.subscribe()
    connection = cast("AsyncConnection", held_connection(async_subscriber))
    order: list[str] = []
    session_close, response_close = connection._session.close, connection._response.aclose

    async def scenario() -> None:
        entered, go = asyncio.Event(), asyncio.Event()

        # Only the first close is held: the session's exit, which a cancelled first close
        # reaches, closes it again.
        async def held_close(code: int = 1000, reason: str = "") -> None:
            if not entered.is_set():
                entered.set()
                await go.wait()
            await session_close(code, reason)

        async def recorded_response_close() -> None:
            await response_close()
            order.append("released")

        async def second_close() -> None:
            await connection.close(1000, "")
            order.append("second returned")

        monkeypatch.setattr(connection._session, "close", held_close)
        monkeypatch.setattr(connection._response, "aclose", recorded_response_close)
        first = asyncio.ensure_future(connection.close(1000, ""))
        await asyncio.wait_for(entered.wait(), LIMIT)
        second = asyncio.ensure_future(second_close())
        for _ in range(5):
            await asyncio.sleep(0)
        assert (order, second.done()) == ([], False)
        if first_ends == "cancelled":
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
        else:
            go.set()
            await asyncio.wait_for(first, LIMIT)
        await asyncio.wait_for(second, LIMIT)

    async_subscriber.run(scenario())

    assert order == ["released", "second returned"]


_CLOSE_CODES = (SyncConnection.close.__code__, SyncConnection._release.__code__)


def _traced_lines(connection: SyncConnection) -> list[tuple[str, int]]:
    """The lines of ``SyncConnection.close`` and its release that a close runs, in order."""
    seen: list[tuple[str, int]] = []

    def local(frame: FrameType, event: str, _arg: object) -> Tracer:
        if event == "line":
            seen.append((frame.f_code.co_name, frame.f_lineno))
        return local

    def trace(frame: FrameType, _event: str, _arg: object) -> Tracer:
        return local if frame.f_code in _CLOSE_CODES else None

    previous = sys.gettrace()
    sys.settrace(trace)
    try:
        connection.close(1000, "")
    finally:
        sys.settrace(previous)
    return seen


def _line_of(function: Any, text: str) -> tuple[str, int]:
    lines, start = inspect.getsourcelines(function)
    index = next(i for i, line in enumerate(lines) if text in line)
    return function.__name__, start + index


def _opened(http: HttpMock) -> tuple[Subscriber, SyncConnection]:
    subscriber = new_subscriber("Client", http)
    subscriber.prepare()
    subscriber.subscribe()
    return subscriber, cast("SyncConnection", held_connection(subscriber))


def _finish(subscriber: Subscriber, connection: SyncConnection) -> None:
    if subscriber.stream.client_close is None:
        # An interrupt after the flag and before the session close leaves the session open,
        # its reader thread with it, which would keep the test process from exiting.
        connection._session.close(1000, "")
        connection._session.__exit__(None, None, None)
        connection._response.close()
    # A close that left its release signal unset would hold the cleanup's own close forever:
    # free it, so such a case fails rather than hangs.
    release = connection._closing
    if release is not None:
        release.set()
    subscriber.finish()


def test_an_interrupt_at_any_line_of_a_close_still_releases_a_waiting_second_close():
    # From the line that sets the closing flag to the session's close, in the order run.
    flag = _line_of(SyncConnection.close, "self._closing = release")
    session = _line_of(SyncConnection._release, "self._session.close(code, reason)")
    probe, probe_connection = _opened(HttpMock())
    try:
        run = _traced_lines(probe_connection)
    finally:
        probe.finish()
    lines = run[run.index(flag) : run.index(session) + 1]

    for line in lines:
        subscriber, connection = _opened(HttpMock())
        at_line, go = threading.Event(), threading.Event()
        outcome: list[str] = []

        def interrupt_at(
            frame: FrameType,
            event: str,
            _arg: object,
            line: tuple[str, int] = line,
            at_line: threading.Event = at_line,
            go: threading.Event = go,
        ) -> Tracer:
            here = (frame.f_code.co_name, frame.f_lineno)
            if event == "line" and here == line and not at_line.is_set():
                at_line.set()
                assert go.wait(LIMIT)
                raise KeyboardInterrupt
            return interrupt_at

        def first_close(
            connection: SyncConnection = connection, outcome: list[str] = outcome
        ) -> None:
            sys.settrace(
                lambda frame, _event, _arg: interrupt_at if frame.f_code in _CLOSE_CODES else None
            )
            try:
                connection.close(1000, "")
            except KeyboardInterrupt:
                outcome.append("interrupted")
            finally:
                sys.settrace(None)

        def second_close(
            connection: SyncConnection = connection, outcome: list[str] = outcome
        ) -> None:
            connection.close(1000, "")
            release = connection._closing
            released = release is not None and release.is_set()
            outcome.append("second returned released" if released else "second returned early")

        first = threading.Thread(target=first_close, daemon=True)
        second = threading.Thread(target=second_close, daemon=True)
        try:
            first.start()
            assert at_line.wait(LIMIT)
            second.start()
            _until(lambda second=second: _parked(second) or not second.is_alive())
            go.set()
            first.join(LIMIT)
            second.join(LIMIT)

            # The first close's ``finally`` releases the second before its caller records
            # the interrupt, so the two may land in either order.
            assert sorted(outcome) == ["interrupted", "second returned released"], f"line {line}"
            if line == flag:
                # Interrupted before the flag: the second close is the closer.
                assert subscriber.stream.client_close == (1000, "")
        finally:
            _finish(subscriber, connection)
