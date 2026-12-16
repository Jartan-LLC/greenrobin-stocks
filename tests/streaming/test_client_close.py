"""Closing a client ends every stream it opened, on a real httpx2 connection to a loopback server.

Each case opens streams on ``Client`` or ``AsyncClient`` against ``LoopbackServer`` and closes
the client: a read blocked on another thread (or a pending ``anext()``) ends with no update and
the server sees close frame 1000, with the client's own httpx2 client and with a caller's,
which stays open. A stream close held inside its session close holds the client's close until
it releases; an upgrade the server holds holds the client's close until its connection is
held and closed, an opening begun meanwhile is refused before sending, and the held one is
refused also when its handshake ends before the close stops its connection. After the close
an opening, or an upgrade driven past the opening's lookup, is refused with nothing sent. Then
one case per edge of a close: closing twice, a stream closed before or after its client, an
opening part way through its handshake, and the failure order of the close, after which the
client stays closed.
"""

import asyncio
import threading
from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, QuoteStream
from greenrobin_stocks._core import (
    AsyncConnection,
    ClientState,
    Connection,
    SyncConnection,
    client as core_client,
    run_sync,
)
from greenrobin_stocks._request import ConnectionFailedError, RequestFailedError
from greenrobin_stocks._request.errors import unsent
from greenrobin_stocks._streaming.errors import QuoteStreamEndedError
from greenrobin_stocks._streaming.opening import CLIENT_CLOSED, upgrade
from greenrobin_stocks._streaming.owner import StreamOwner
from tests.streaming import messages
from tests.streaming.conftest import Subscriber
from tests.streaming.loopback import (
    LIMIT,
    LoopbackServer,
    answer_reads,
    logged_in,
    route,
    until,
    waiting_in,
)

pytestmark = pytest.mark.unit

END = object()


class Run(threading.Thread):
    """A daemon thread that keeps what its call returned or raised."""

    def __init__(self, call: Callable[[], object]) -> None:
        super().__init__(daemon=True)
        self._call = call
        self.result: object = None
        self.raised: BaseException | None = None

    def run(self) -> None:
        try:
            self.result = self._call()
        except BaseException as exc:
            self.raised = exc

    def finished(self) -> "Run":
        """Wait for the call to end; fail if it doesn't within ``LIMIT``."""
        self.join(LIMIT)
        assert not self.is_alive(), "the call never returned"
        return self


@pytest.fixture
def opened() -> Iterator[list[Client | AsyncClient | httpx2.Client]]:
    """Clients and caller-built httpx2 clients a case made, closed after it if still open."""
    made: list[Client | AsyncClient | httpx2.Client] = []
    yield made
    for each in made:
        if isinstance(each, Client | httpx2.Client):
            each.close()
        else:
            asyncio.run(each.close())


def _server(handshake: bool) -> Iterator[LoopbackServer]:
    server = LoopbackServer(handshake=handshake)
    restore = route(server, answer_reads)
    try:
        yield server
    finally:
        restore()
        server.close()


@pytest.fixture
def server() -> Iterator[LoopbackServer]:
    """A loopback server that answers the handshake, routed to."""
    yield from _server(handshake=True)


@pytest.fixture
def silent_server() -> Iterator[LoopbackServer]:
    """A loopback server that never sends the handshake's replies, routed to."""
    yield from _server(handshake=False)


def new_client(opened: list[Any], http_client: httpx2.Client | None = None) -> Client:
    """A logged-in ``Client``, on ``http_client`` or its own, closed after the case."""
    client = Client(http_client=http_client)
    logged_in(client)
    opened.append(client)
    return client


def new_async_client(
    opened: list[Any], http_client: httpx2.AsyncClient | None = None
) -> AsyncClient:
    """A logged-in ``AsyncClient``, on ``http_client`` or its own, closed after the case."""
    client = AsyncClient(http_client=http_client)
    logged_in(client)
    opened.append(client)
    return client


def subscribe(client: Client) -> QuoteStream:
    """Open a stream of ``messages.SYMBOLS`` on ``client``."""
    return client.stream_quotes(messages.SYMBOLS)


def blocked_read(quotes: QuoteStream) -> Run:
    """A read of ``quotes`` on another thread, returned once it waits for a message."""
    reader = Run(lambda: next(quotes, END))
    reader.start()
    until(lambda: waiting_in(reader, SyncConnection.receive))
    return reader


def assert_closed_normally(server: LoopbackServer, index: int = 0) -> None:
    """The ``index``-th connection's client sent close 1000 and shut its socket down."""
    peer = server.peer(index)
    assert peer.closed.wait(LIMIT), "no close frame arrived"
    assert peer.close_code == 1000
    assert peer.ended.wait(LIMIT), "the socket was never shut down"


def recording(
    monkeypatch: pytest.MonkeyPatch, state: ClientState, name: str
) -> tuple[threading.Event, list[Any]]:
    """Wrap ``state``'s method ``name``: an event set as it is entered, and its arguments."""
    entered = threading.Event()
    calls: list[Any] = []
    original = getattr(state, name)

    def wrapper(*args: Any) -> Any:
        calls.append(args)
        entered.set()
        return original(*args)

    monkeypatch.setattr(state, name, wrapper)
    return entered, calls


def held_session_close(
    monkeypatch: pytest.MonkeyPatch, client: Client
) -> tuple[threading.Event, threading.Event, list[tuple[int, str | None]]]:
    """Hold the first session close of ``client``'s one stream until ``release`` is set.

    Returns:
        The event set as the held close begins, ``release``, and each session close's code
        and reason.
    """
    (connection,) = client._state.open_streams()
    assert isinstance(connection, SyncConnection)
    session = connection._session  # pyright: ignore[reportPrivateUsage]
    entered, release = threading.Event(), threading.Event()
    session_close = session.close
    calls: list[tuple[int, str | None]] = []

    def held_close(code: int = 1000, reason: str | None = None) -> None:
        calls.append((code, reason))
        # Held once: the session's own exit closes it again, with no reason.
        if not entered.is_set():
            entered.set()
            assert release.wait(LIMIT)
        session_close(code, reason)

    monkeypatch.setattr(session, "close", held_close)
    return entered, release, calls


# A read blocked on another thread, and a pending anext()


@pytest.mark.parametrize("own", [True, False], ids=["own", "caller's"])
def test_closing_a_client_ends_a_read_blocked_on_another_thread(
    server: LoopbackServer, opened: list[Any], own: bool
):
    caller = None if own else httpx2.Client()
    if caller is not None:
        opened.append(caller)
    client = new_client(opened, caller)
    reader = blocked_read(subscribe(client))

    client.close()

    assert reader.finished().result is END
    assert reader.raised is None
    assert_closed_normally(server)
    assert client._state.open_streams() == ()
    if caller is None:
        assert client._state.http.is_closed
    else:
        assert not caller.is_closed


def test_closing_an_async_client_ends_a_pending_read_cleanly(
    server: LoopbackServer, opened: list[Any]
):
    client = new_async_client(opened)

    async def case() -> None:
        quotes = await client.stream_quotes(messages.SYMBOLS)
        pending = asyncio.ensure_future(anext(quotes))
        await asyncio.sleep(0.05)
        assert not pending.done()

        await client.close()

        with pytest.raises(StopAsyncIteration):
            await asyncio.wait_for(pending, LIMIT)

    asyncio.run(case())
    assert_closed_normally(server)
    assert client._state.http.is_closed


# The race: a stream close already running when the client closes


def test_the_client_close_waits_for_a_stream_close_another_thread_began(
    server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_client(opened)
    quotes = subscribe(client)
    entered, release, _ = held_session_close(monkeypatch, client)
    stream_closer = Run(quotes.close)
    stream_closer.start()
    assert entered.wait(LIMIT)

    client_closer = Run(client.close)
    client_closer.start()
    until(lambda: waiting_in(client_closer, SyncConnection.close))
    release.set()

    assert client_closer.finished().raised is None
    assert stream_closer.finished().raised is None
    assert_closed_normally(server)
    assert client._state.http.is_closed


def test_the_async_client_close_waits_for_a_stream_close_another_task_began(
    server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_async_client(opened)

    async def case() -> None:
        quotes = await client.stream_quotes(messages.SYMBOLS)
        (connection,) = client._state.open_streams()
        assert isinstance(connection, AsyncConnection)
        session = connection._session  # pyright: ignore[reportPrivateUsage]
        entered, release = asyncio.Event(), asyncio.Event()
        session_close = session.close

        async def held_close(code: int = 1000, reason: str | None = None) -> None:
            if not entered.is_set():
                entered.set()
                await release.wait()
            await session_close(code, reason)

        monkeypatch.setattr(session, "close", held_close)
        stream_closer = asyncio.ensure_future(quotes.aclose())
        await entered.wait()
        client_closer = asyncio.ensure_future(client.close())
        for _ in range(20):
            await asyncio.sleep(0)
        assert not client_closer.done()

        release.set()
        await asyncio.wait_for(asyncio.gather(stream_closer, client_closer), LIMIT)

    asyncio.run(case())
    assert_closed_normally(server)
    assert client._state.http.is_closed


# An upgrade in flight when the client closes


def test_the_client_close_waits_for_an_upgrade_in_flight_and_refuses_a_new_one(
    server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_client(opened)
    state = client._state
    closing, _ = recording(monkeypatch, state, "wait_no_upgrades")
    _, added = recording(monkeypatch, state, "add_stream")
    server.answer_upgrades.clear()
    opener = Run(lambda: subscribe(client))
    opener.start()
    assert server.upgrade_seen.wait(LIMIT)
    closer = Run(client.close)
    closer.start()
    assert closing.wait(LIMIT)

    with pytest.raises(ConnectionFailedError, match=CLIENT_CLOSED):
        subscribe(client)
    assert closer.is_alive()
    server.answer_upgrades.set()

    assert closer.finished().raised is None
    (connection,) = (call[0] for call in added)
    assert connection.stopped
    assert state.open_streams() == ()
    assert isinstance(opener.finished().raised, ConnectionFailedError)
    assert CLIENT_CLOSED in str(opener.raised)
    assert_closed_normally(server)
    assert server.upgrades == 1


def test_the_async_client_close_waits_for_an_upgrade_in_flight_and_refuses_a_new_one(
    silent_server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    # A silent server: the close can land before the connection's task first reads, and a
    # socket closed with the server's messages unread is reset, which may drop the close frame.
    server = silent_server
    client = new_async_client(opened)
    state = client._state
    _, added = recording(monkeypatch, state, "add_stream")
    await_no_upgrades = state.await_no_upgrades
    server.answer_upgrades.clear()

    async def case() -> None:
        closing = asyncio.Event()

        async def awaited() -> None:
            closing.set()
            await await_no_upgrades()

        monkeypatch.setattr(state, "await_no_upgrades", awaited)
        opener = asyncio.ensure_future(client.stream_quotes(messages.SYMBOLS))
        assert await asyncio.to_thread(server.upgrade_seen.wait, LIMIT)
        closer = asyncio.ensure_future(client.close())
        await asyncio.wait_for(closing.wait(), LIMIT)

        with pytest.raises(ConnectionFailedError, match=CLIENT_CLOSED):
            await client.stream_quotes(messages.SYMBOLS)
        assert not closer.done()
        server.answer_upgrades.set()

        await asyncio.wait_for(closer, LIMIT)
        (connection,) = (call[0] for call in added)
        assert connection.stopped
        assert state.open_streams() == ()
        with pytest.raises(ConnectionFailedError, match=CLIENT_CLOSED):
            await asyncio.wait_for(opener, LIMIT)

    asyncio.run(case())
    assert_closed_normally(server)
    assert server.upgrades == 1


def test_an_opening_that_ends_before_the_client_close_stops_it_still_raises(
    server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_client(opened)
    state = client._state
    closing = threading.Event()
    wait_no_upgrades = state.wait_no_upgrades
    server.answer_upgrades.clear()
    opener = Run(lambda: subscribe(client))

    def opening_ends_first() -> None:
        closing.set()
        wait_no_upgrades()
        # The close is marked and the upgrade has ended: the opening runs to its end before
        # the close stops anything.
        opener.finished()

    monkeypatch.setattr(state, "wait_no_upgrades", opening_ends_first)
    opener.start()
    assert server.upgrade_seen.wait(LIMIT)
    closer = Run(client.close)
    closer.start()
    assert closing.wait(LIMIT)
    server.answer_upgrades.set()

    assert closer.finished().raised is None
    assert isinstance(opener.raised, ConnectionFailedError), opener.result
    assert CLIENT_CLOSED in str(opener.raised)
    assert state.open_streams() == ()
    assert_closed_normally(server)


def test_an_async_opening_that_ends_before_the_client_close_stops_it_still_raises(
    server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_async_client(opened)
    state = client._state
    await_no_upgrades = state.await_no_upgrades
    server.answer_upgrades.clear()

    async def case() -> None:
        closing = asyncio.Event()
        opener = asyncio.ensure_future(client.stream_quotes(messages.SYMBOLS))

        async def opening_ends_first() -> None:
            closing.set()
            await await_no_upgrades()
            # As in the blocking case: the opening ends before the close stops anything.
            await asyncio.wait_for(asyncio.wait({opener}), LIMIT)

        monkeypatch.setattr(state, "await_no_upgrades", opening_ends_first)
        assert await asyncio.to_thread(server.upgrade_seen.wait, LIMIT)
        closer = asyncio.ensure_future(client.close())
        await asyncio.wait_for(closing.wait(), LIMIT)
        server.answer_upgrades.set()

        await asyncio.wait_for(closer, LIMIT)
        with pytest.raises(ConnectionFailedError, match=CLIENT_CLOSED):
            await opener

    asyncio.run(case())
    assert client._state.open_streams() == ()
    assert_closed_normally(server)


@pytest.mark.parametrize("refused", [True, False], ids=["answered 500", "transport failed"])
def test_an_upgrade_that_opens_nothing_is_no_longer_in_flight(
    subscriber: Subscriber, refused: bool
):
    state = subscriber.state
    if refused:
        subscriber.stream.refuse(500, json={"detail": "synthetic refusal"})
    else:

        def fail_upgrades(request: httpx2.Request) -> None:
            if request.headers.get("Upgrade") == "websocket":
                raise httpx2.ConnectError("synthetic")

        async def fail_upgrades_async(request: httpx2.Request) -> None:
            fail_upgrades(request)

        http = state.http
        http.event_hooks["request"].append(
            fail_upgrades_async if isinstance(http, httpx2.AsyncClient) else fail_upgrades
        )
    subscriber.prepare()

    with pytest.raises(RequestFailedError):
        subscriber.subscribe()

    if subscriber.kind == "Client":
        waiter = Run(state.wait_no_upgrades)
        waiter.start()
        assert waiter.finished().raised is None
    else:
        subscriber.run(asyncio.wait_for(state.await_no_upgrades(), LIMIT))
    assert state.open_streams() == ()


# Closing twice, a stream closed before or after its client, an opening part way through its
# handshake


def test_closing_twice_and_from_two_threads_at_once_closes_each_stream_once(
    server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_client(opened)
    subscribe(client)
    entered, release, frames = held_session_close(monkeypatch, client)
    first = Run(client.close)
    first.start()
    assert entered.wait(LIMIT)
    second = Run(client.close)
    second.start()
    until(lambda: waiting_in(second, SyncConnection.close))
    release.set()
    assert first.finished().raised is None
    assert second.finished().raised is None

    client.close()

    # Only the library's close passes a reason; httpx2's own later closes send nothing more.
    assert [frame for frame in frames if frame[1] == ""] == [(1000, "")]
    assert_closed_normally(server)
    assert client._state.open_streams() == ()
    assert client._state.http.is_closed


def test_a_stream_closed_before_its_client_is_left_alone_by_the_clients_close(
    server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_client(opened)
    quotes = subscribe(client)
    quotes.close()
    tracked: list[Connection] = []

    def close_stream_sync(_: ClientState, connection: Connection) -> None:
        tracked.append(connection)

    monkeypatch.setattr(core_client, "close_stream_sync", close_stream_sync)

    client.close()
    quotes.close()

    assert tracked == []
    assert next(quotes, END) is END
    assert_closed_normally(server)
    assert client._state.http.is_closed


def test_a_stream_closed_after_its_client_closes_nothing_new(
    server: LoopbackServer, opened: list[Any]
):
    client = new_client(opened)
    quotes = subscribe(client)
    client.close()

    quotes.close()

    assert next(quotes, END) is END
    assert client._state.open_streams() == ()
    assert_closed_normally(server)


def test_an_opening_part_way_through_its_handshake_raises_connection_failed(
    silent_server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_client(opened)
    held, _ = recording(monkeypatch, client._state, "add_stream")
    opener = Run(lambda: subscribe(client))
    opener.start()
    assert held.wait(LIMIT)
    until(lambda: waiting_in(opener, SyncConnection.receive))

    client.close()

    assert isinstance(opener.finished().raised, ConnectionFailedError)
    assert CLIENT_CLOSED in str(opener.raised)
    assert client._state.open_streams() == ()
    assert_closed_normally(silent_server)


def test_an_async_opening_part_way_through_its_handshake_raises_connection_failed(
    silent_server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_async_client(opened)
    state = client._state
    add_stream = state.add_stream

    async def case() -> None:
        held = asyncio.Event()

        def recorded(connection: Connection, attempt: object) -> None:
            add_stream(connection, attempt)
            held.set()

        monkeypatch.setattr(state, "add_stream", recorded)
        opener = asyncio.ensure_future(client.stream_quotes(messages.SYMBOLS))
        await asyncio.wait_for(held.wait(), LIMIT)

        await client.close()

        with pytest.raises(ConnectionFailedError, match=CLIENT_CLOSED) as raised:
            await asyncio.wait_for(opener, LIMIT)
        assert not isinstance(raised.value, QuoteStreamEndedError)

    asyncio.run(case())
    assert client._state.open_streams() == ()
    assert_closed_normally(silent_server)


# After the close


@pytest.fixture
def lookups() -> Iterator[tuple[LoopbackServer, list[httpx2.Request]]]:
    """A loopback server that answers the handshake, and every other request it was sent."""
    server = LoopbackServer(handshake=True)
    sent: list[httpx2.Request] = []

    def recorded(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return answer_reads(request)

    restore = route(server, recorded)
    try:
        yield server, sent
    finally:
        restore()
        server.close()


def assert_refused_unsent(error: ConnectionFailedError) -> None:
    """The closed client's refusal of an opening that sent nothing."""
    assert CLIENT_CLOSED in str(error)
    assert unsent(error)


@pytest.mark.parametrize("own", [True, False], ids=["own", "caller's"])
def test_after_the_close_an_opening_is_refused_with_no_lookup_sent(
    lookups: tuple[LoopbackServer, list[httpx2.Request]], opened: list[Any], own: bool
):
    server, sent = lookups
    caller = None if own else httpx2.Client()
    if caller is not None:
        opened.append(caller)
    client = new_client(opened, caller)
    client.close()

    with pytest.raises(ConnectionFailedError) as raised:
        subscribe(client)

    assert_refused_unsent(raised.value)
    assert sent == []
    assert server.upgrades == 0


@pytest.mark.parametrize("own", [True, False], ids=["own", "caller's"])
def test_after_the_close_an_async_opening_is_refused_with_no_lookup_sent(
    lookups: tuple[LoopbackServer, list[httpx2.Request]], opened: list[Any], own: bool
):
    server, sent = lookups

    async def case() -> None:
        caller = None if own else httpx2.AsyncClient()
        client = new_async_client(opened, caller)
        await client.close()

        with pytest.raises(ConnectionFailedError) as raised:
            await client.stream_quotes(messages.SYMBOLS)

        assert_refused_unsent(raised.value)
        if caller is not None:
            assert not caller.is_closed
            await caller.aclose()

    asyncio.run(case())
    assert sent == []
    assert server.upgrades == 0


@pytest.mark.parametrize("own", [True, False], ids=["own", "caller's"])
def test_after_the_close_an_upgrade_past_the_lookup_sends_nothing(
    lookups: tuple[LoopbackServer, list[httpx2.Request]], opened: list[Any], own: bool
):
    server, sent = lookups
    caller = None if own else httpx2.Client()
    if caller is not None:
        opened.append(caller)
    client = new_client(opened, caller)
    client.close()

    with pytest.raises(ConnectionFailedError) as raised:
        run_sync(client._state, upgrade(client._state, StreamOwner(client._state)))

    assert_refused_unsent(raised.value)
    assert sent == []
    assert server.upgrades == 0
    assert client._state.open_streams() == ()


def assert_stays_closed(client: Client) -> None:
    """After a close, even one that raised or was cut short, no upgrade or opening begins."""
    attempt = object()
    began = client._state.begin_upgrade(attempt)
    # Ended before the check, so a failing case doesn't leave the teardown's close waiting.
    client._state.end_upgrade(attempt)
    assert not began, "the closed mark was cleared"
    with pytest.raises(ConnectionFailedError, match=CLIENT_CLOSED):
        subscribe(client)


# The close's failure order


class CloseFailed(Exception):  # noqa: N818 -- the case's own failure, not an error the library names
    """What a case's connection close raises after closing."""


def failing_first_close(
    monkeypatch: pytest.MonkeyPatch, client: Client, failure: BaseException
) -> tuple[Connection, Connection]:
    """Two open streams; the first one's connection close closes, then raises ``failure``."""
    subscribe(client)
    subscribe(client)
    first, second = client._state.open_streams()
    assert isinstance(first, SyncConnection)

    def close(code: int, reason: str) -> None:
        SyncConnection.close(first, code, reason)
        raise failure

    monkeypatch.setattr(first, "close", close)
    return first, second


def test_a_connection_close_that_raises_stops_neither_the_others_nor_the_httpx2_close(
    server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_client(opened)
    failure = CloseFailed("synthetic close failure")
    _, second = failing_first_close(monkeypatch, client, failure)

    with pytest.raises(CloseFailed) as raised:
        client.close()

    assert raised.value is failure
    assert second.stopped
    assert_closed_normally(server, 1)
    assert client._state.http.is_closed
    assert client._state.open_streams() == ()
    assert_stays_closed(client)


def test_an_interrupt_from_a_connection_close_propagates_and_a_later_close_closes_the_rest(
    server: LoopbackServer, opened: list[Any], monkeypatch: pytest.MonkeyPatch
):
    client = new_client(opened)
    interrupt = KeyboardInterrupt()
    _, second = failing_first_close(monkeypatch, client, interrupt)

    with pytest.raises(KeyboardInterrupt) as raised:
        client.close()

    assert raised.value is interrupt
    assert not second.stopped
    assert not client._state.http.is_closed
    assert_stays_closed(client)

    client.close()

    assert_closed_normally(server, 1)
    assert client._state.open_streams() == ()
    assert client._state.http.is_closed
