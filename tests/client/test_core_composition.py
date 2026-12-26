"""The client core's composition: a run's ledger, the effect path, the hook loop, the login guard.

``_perform_sync`` hands a lock to the run's ``_Ledger`` and returns the ledger's handle. An
open effect returns its connection, recorded among the client's open streams before the
routine resumes with it, so the client's close ends it whatever then ends the run, and leaves
the rest of the client's state and the run's ledger as they were. ``_construct`` runs each
slot's hook from ``SLOTS``, and the login guard refuses a client not logged in.
"""

import asyncio
from collections.abc import Iterator
from types import ModuleType

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import _clients, _request, _sessions
from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    Connection,
    LoginRequiredError,
    SyncCore,
    close_stream_async,
    close_stream_sync,
    drivers,
    new_async_state,
    new_sync_state,
    requires_login,
)
from greenrobin_stocks._core.connection import (
    AsyncConnection,
    SyncConnection,
)
from greenrobin_stocks._core.effects import LockEffect, OpenEffect
from tests.harness import ScriptedStream, build_client

pytestmark = pytest.mark.unit


def refuse(request: httpx2.Request) -> httpx2.Response:
    raise AssertionError(f"nothing is sent here: {request.url}")


@pytest.fixture
def state() -> Iterator[ClientState]:
    with httpx2.Client(transport=httpx2.MockTransport(refuse)) as http:
        yield new_sync_state(http)


# The sync run's ledger


def test_perform_sync_returns_a_handle_on_a_lock_the_ledger_holds(state: ClientState):
    name = "core-composition-perform"
    ledger = drivers._Ledger()

    handle = drivers._perform_sync(drivers.sync_http(state), state, LockEffect(name), ledger)

    assert isinstance(handle, drivers._ThreadLockHandle)
    assert handle.lock is drivers._thread_lock(name)
    assert handle.lock.locked()
    ledger.release_all()
    assert not handle.lock.locked()


def test_a_handle_releases_its_lock_once_and_a_second_call_frees_nothing():
    name = "core-composition-release-once"
    ledger = drivers._Ledger()
    first = ledger.hold(name)
    first.release()
    assert not first.lock.locked()

    second = ledger.hold(name)
    first.release()

    assert second.lock is first.lock
    assert second.lock.locked()
    second.release()
    assert not second.lock.locked()


def test_release_all_frees_every_lock_still_held_and_leaves_its_handles_inert():
    ledger = drivers._Ledger()
    released = ledger.hold("core-composition-released")
    released.release()
    kept = [ledger.hold("core-composition-kept-a"), ledger.hold("core-composition-kept-b")]

    ledger.release_all()

    assert not any(handle.lock.locked() for handle in kept)
    # A later run's hold of the same name stays held when the ended run's handle is released.
    later = drivers._Ledger().hold("core-composition-kept-a")
    kept[0].release()
    assert later.lock.locked()
    later.release()


# The open effect

FEED = "wss://stream.example.test/feed/"


def records(state: ClientState) -> tuple[tuple[Connection, ...], set[object], bool]:
    """The client's records an opening could touch: open streams, upgrades, the closed mark."""
    return state.open_streams(), set(state._upgrades), state.closed


def test_a_sync_open_effect_records_its_connection_among_the_open_streams_and_nowhere_else():
    # GIVEN a Client whose opening is answered 101, a run's ledger, and an open effect
    client = build_client(greenrobin_stocks.Client, handler=refuse, stream=ScriptedStream())
    state = client._state
    ledger = drivers._Ledger()
    request = state.http.build_request("GET", FEED)
    effect = OpenEffect(request, ("bearer",))
    streams, upgrades, closing = records(state)
    assert streams == ()

    # WHEN the effect path performs it
    answer = drivers._perform_sync(drivers.sync_http(state), state, effect, ledger)

    # THEN it returns the open connection, recorded among the open streams and nowhere else
    try:
        assert isinstance(answer, SyncConnection)
        assert records(state) == ((answer,), upgrades, closing)
        assert ledger._held == []
    finally:
        if isinstance(answer, SyncConnection):
            close_stream_sync(state, answer)
        drivers.sync_http(state).close()


def test_an_async_open_effect_records_its_connection_among_the_open_streams_and_nowhere_else():
    # GIVEN an AsyncClient whose opening is answered 101, and an open effect
    client = build_client(greenrobin_stocks.AsyncClient, handler=refuse, stream=ScriptedStream())
    state = client._state
    request = state.http.build_request("GET", FEED)
    effect = OpenEffect(request, ("bearer",))
    streams, upgrades, closing = records(state)
    assert streams == ()

    async def main() -> None:
        # WHEN the effect path performs it
        answer = await drivers._perform_async(drivers.async_http(state), state, effect)

        # THEN it returns the open connection, recorded among the open streams and nowhere
        # else
        try:
            assert isinstance(answer, AsyncConnection)
            assert records(state) == ((answer,), upgrades, closing)
        finally:
            if isinstance(answer, AsyncConnection):
                await close_stream_async(state, answer)
            await drivers.async_http(state).aclose()

    asyncio.run(main())


# The hook loop


def stand_in(name: str, calls: list[tuple[str, ClientState, dict[str, object]]]) -> ModuleType:
    module = ModuleType(name)

    def construct(state: ClientState, **settings: object) -> None:
        calls.append((name, state, settings))

    setattr(module, "construct", construct)  # noqa: B010 -- a fresh module has no such attribute
    return module


@pytest.mark.parametrize("cls", [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient])
def test_construct_runs_each_slot_hook_once_in_the_tuples_order_with_its_settings(
    cls: type[greenrobin_stocks.Client | greenrobin_stocks.AsyncClient],
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[tuple[str, ClientState, dict[str, object]]] = []
    stand_ins = {
        slot: stand_in(f"stand-in-{index}", calls) for index, slot in enumerate(_clients.SLOTS)
    }
    # Reversed, so the calls follow the tuple, not an order written in ``_construct``.
    monkeypatch.setattr(_clients, "SLOTS", tuple(reversed(stand_ins.values())))
    monkeypatch.setattr(_clients, "_request", stand_ins[_request])
    monkeypatch.setattr(_clients, "_sessions", stand_ins[_sessions])

    client = cls(timeout=5, max_retries=3, session_name="x", keep_alive_age=None)

    assert [name for name, _, _ in calls] == [module.__name__ for module in _clients.SLOTS]
    assert all(given is client._state for _, given, _ in calls)
    settings = {name: given for name, _, given in calls}
    assert settings.pop(stand_ins[_request].__name__) == {"timeout": 5, "max_retries": 3}
    assert settings.pop(stand_ins[_sessions].__name__) == {
        "session_dir": None,
        "session_name": "x",
        "store_session": True,
        "expires_in": 86400,
        "scope": "internal",
        "keep_alive_age": None,
    }
    assert all(given == {} for given in settings.values())


# The login guard


class SyncGuarded(SyncCore):
    def __init__(self) -> None:
        self._state = new_sync_state(httpx2.Client(transport=httpx2.MockTransport(refuse)))

    @requires_login
    def guarded(self) -> str:
        return "ran"


class AsyncGuarded(AsyncCore):
    def __init__(self) -> None:
        self._state = new_async_state(httpx2.AsyncClient(transport=httpx2.MockTransport(refuse)))

    @requires_login
    async def guarded(self) -> str:
        return "ran"


def test_the_guard_refuses_a_sync_client_not_logged_in_and_runs_on_a_logged_in_one():
    with SyncGuarded() as client:
        with pytest.raises(
            LoginRequiredError, match=r"^guarded needs a logged-in client: call login\(\) first$"
        ):
            client.guarded()
        client._state.set_logged_in(True)

        assert client.guarded() == "ran"


def test_the_guard_refuses_an_async_client_not_logged_in_and_runs_on_a_logged_in_one():
    async def main() -> str:
        async with AsyncGuarded() as client:
            with pytest.raises(
                LoginRequiredError,
                match=r"^guarded needs a logged-in client: call login\(\) first$",
            ):
                await client.guarded()
            client._state.set_logged_in(True)
            return await client.guarded()

    assert asyncio.run(main()) == "ran"
