"""The client core's composition: a run's ledger, the effect path, the hook loop, the login guard.

``_perform_sync`` hands a lock to the run's ``_Ledger`` and returns the ledger's handle. An
open effect returns its connection and records it nowhere: from ``_perform_sync`` and
``_perform_async`` down to ``open_sync`` and ``open_async``, the effect path mutates no list
it is given, and an open effect leaves the client's state and the run's ledger as they were.
The one change it makes to what it is given is the WebSocket handshake headers the open
routine adds to the effect's request, which the routine built for that opening. Its caller,
the driver, hands an untaken connection to the client's close only when the run ends early.
``_construct`` runs each slot's hook from ``SLOTS``; and ``_check_login`` reads the
logged-in flag with no suppression.
"""

import ast
import asyncio
import inspect
import textwrap
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import _clients, _request, _sessions
from greenrobin_stocks._core import (
    AsyncCore,
    ClientState,
    LoginRequiredError,
    SyncCore,
    client as core_client,
    drivers,
    new_async_state,
    new_sync_state,
    requires_login,
)
from greenrobin_stocks._core.connection import (
    AsyncConnection,
    SyncConnection,
    open_async,
    open_sync,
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


def function_tree(function: Callable[..., object]) -> ast.FunctionDef | ast.AsyncFunctionDef:
    [tree] = ast.parse(textwrap.dedent(inspect.getsource(function))).body
    assert isinstance(tree, ast.FunctionDef | ast.AsyncFunctionDef)
    return tree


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


MUTATING = {"append", "extend", "remove", "pop"}


def mutating_calls(tree: ast.AST) -> list[str]:
    return [
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in MUTATING
    ]


@pytest.mark.parametrize(
    "function",
    [
        drivers._perform_sync,
        drivers._perform_async,
        drivers._connect_sync,
        drivers._connect_async,
        open_sync,
        open_async,
    ],
    ids=lambda function: function.__name__,
)
def test_the_effect_path_calls_no_list_mutation(function: Callable[..., object]):
    assert mutating_calls(function_tree(function)) == []


def test_the_mutation_walk_finds_a_mutating_call():
    planted = ast.parse("def f(ledger, held):\n    ledger.extend((held,))\n    ledger.pop()\n")

    assert mutating_calls(planted) == ["extend", "pop"]


# The open effect

FEED = "wss://stream.example.test/feed/"


def records(state: ClientState) -> object:
    """The client's records an opening could touch: open streams, upgrades, the closing mark."""
    return state.open_streams(), set(state._upgrades), state._closing


def test_a_sync_open_effect_returns_its_connection_and_changes_nothing_its_caller_owns():
    # GIVEN a Client whose opening is answered 101, a run's ledger, and an open effect
    client = build_client(greenrobin_stocks.Client, handler=refuse, stream=ScriptedStream())
    state = client._state
    ledger = drivers._Ledger()
    request = state.http.build_request("GET", FEED)
    effect = OpenEffect(request, ("bearer",))
    before = records(state)

    # WHEN the effect path performs it
    answer = drivers._perform_sync(drivers.sync_http(state), state, effect, ledger)

    # THEN it returns the open connection, recorded nowhere its caller owns
    try:
        assert isinstance(answer, SyncConnection)
        assert records(state) == before
        assert ledger._held == []
        assert (effect.request, effect.subprotocols) == (request, ("bearer",))
    finally:
        if isinstance(answer, SyncConnection):
            answer.close(1000, "")
        drivers.sync_http(state).close()


def test_an_async_open_effect_returns_its_connection_and_changes_nothing_its_caller_owns():
    # GIVEN an AsyncClient whose opening is answered 101, and an open effect
    client = build_client(greenrobin_stocks.AsyncClient, handler=refuse, stream=ScriptedStream())
    state = client._state
    request = state.http.build_request("GET", FEED)
    effect = OpenEffect(request, ("bearer",))
    before = records(state)

    async def main() -> None:
        # WHEN the effect path performs it
        answer = await drivers._perform_async(drivers.async_http(state), state, effect)

        # THEN it returns the open connection, recorded nowhere its caller owns
        try:
            assert isinstance(answer, AsyncConnection)
            assert records(state) == before
            assert (effect.request, effect.subprotocols) == (request, ("bearer",))
        finally:
            if isinstance(answer, AsyncConnection):
                await answer.close(1000, "")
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
        "session_path": None,
        "session_name": "x",
        "store_session": True,
        "expires_in": 86400,
        "scope": "internal",
        "keep_alive_age": None,
    }
    assert all(given == {} for given in settings.values())


def hooks_named(tree: ast.AST, slot_names: set[str]) -> list[str]:
    return [
        node.value.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and node.attr == "construct"
        and isinstance(node.value, ast.Name)
        and node.value.id in slot_names
    ]


SLOT_MODULE_NAMES = {slot.__name__.rsplit(".", 1)[1] for slot in _clients.SLOTS}


def test_construct_names_no_slot_hook():
    assert hooks_named(function_tree(_clients._construct), SLOT_MODULE_NAMES) == []


def test_the_hook_walk_finds_a_named_slot_hook():
    planted = ast.parse("def f(state):\n    _models.construct(state)\n    slot.construct(state)\n")

    assert hooks_named(planted, SLOT_MODULE_NAMES) == ["_models"]


# The login guard


def test_the_core_client_module_holds_no_pyright_suppression():
    assert "pyright: ignore" not in Path(core_client.__file__).read_text(encoding="utf-8")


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
            LoginRequiredError, match=r"^guarded can only be called when logged in$"
        ):
            client.guarded()
        client._state.set_logged_in(True)

        assert client.guarded() == "ran"


def test_the_guard_refuses_an_async_client_not_logged_in_and_runs_on_a_logged_in_one():
    async def main() -> str:
        async with AsyncGuarded() as client:
            with pytest.raises(
                LoginRequiredError, match=r"^guarded can only be called when logged in$"
            ):
                await client.guarded()
            client._state.set_logged_in(True)
            return await client.guarded()

    assert asyncio.run(main()) == "ran"
