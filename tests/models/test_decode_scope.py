"""The decode scope: pairs held for one client call, by leaf identity, per thread and task.

The drivers' cases run a routine on ``run_sync`` and ``run_async`` over states with their own
httpx2 clients; no routine here sends a request.
"""

import asyncio
import threading
from collections.abc import Callable, Iterator
from decimal import Decimal

import httpx2
import pytest

from greenrobin_stocks._core import (
    ClientState,
    Routine,
    new_async_state,
    new_sync_state,
    run_async,
    run_sync,
    wait,
)
from greenrobin_stocks._core.decode_scope import decode_scope, is_open, pair, twin_of

pytestmark = pytest.mark.unit

TWIN = Decimal("0.123456789012345678901")


def new_leaf() -> float:
    """A float object of its own, equal to every other this returns."""
    return float("0.123456789012345678901")


@pytest.fixture
def sync_state() -> Iterator[ClientState]:
    with httpx2.Client() as http:
        yield new_sync_state(http)


@pytest.fixture
def async_state() -> Iterator[ClientState]:
    http = httpx2.AsyncClient()
    yield new_async_state(http)
    asyncio.run(http.aclose())


def pairing(leaf: float, seen: list[bool]) -> Routine[Decimal | None]:
    """Record whether a scope is open, pair ``leaf``, and return what it reads back."""
    seen.append(is_open())
    pair(leaf, TWIN)
    yield from wait(0)
    return twin_of(leaf)


def failing(leaf: float, failure: BaseException) -> Routine[None]:
    pair(leaf, TWIN)
    yield from wait(0)
    raise failure


# Outside and inside a scope


def test_outside_a_scope_nothing_is_open_and_a_pair_is_dropped():
    leaf = new_leaf()

    pair(leaf, TWIN)

    assert not is_open()
    assert twin_of(leaf) is None


def test_a_pair_is_found_by_the_very_leaf_only():
    leaf, equal = new_leaf(), new_leaf()
    assert leaf == equal
    assert leaf is not equal

    with decode_scope():
        assert is_open()
        pair(leaf, TWIN)

        assert twin_of(leaf) is TWIN
        assert twin_of(equal) is None


def test_a_scope_opened_inside_an_open_one_keeps_the_outer_one_and_its_pairs():
    outer, inner = new_leaf(), new_leaf()

    with decode_scope():
        pair(outer, TWIN)
        with decode_scope():
            assert twin_of(outer) is TWIN
            pair(inner, TWIN)

        assert is_open()
        assert twin_of(outer) is TWIN
        assert twin_of(inner) is TWIN
    assert not is_open()
    assert twin_of(outer) is None


def test_a_scope_is_closed_when_its_block_raises():
    leaf = new_leaf()

    def failing_block() -> None:
        with decode_scope():
            pair(leaf, TWIN)
            raise ValueError("synthetic")

    with pytest.raises(ValueError, match="synthetic"):
        failing_block()

    assert not is_open()
    assert twin_of(leaf) is None


# One scope per driver call (E-12)


def test_run_sync_runs_the_routine_in_a_scope_closed_once_it_returns(sync_state: ClientState):
    leaf = new_leaf()
    seen: list[bool] = []

    read_back = run_sync(sync_state, pairing(leaf, seen))

    assert seen == [True]
    assert read_back is TWIN
    assert not is_open()
    assert twin_of(leaf) is None


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(RuntimeError("synthetic"), id="exception"),
        pytest.param(KeyboardInterrupt(), id="interrupt"),
    ],
)
def test_run_sync_closes_its_scope_when_the_routine_raises(
    sync_state: ClientState, failure: BaseException
):
    leaf = new_leaf()

    with pytest.raises(type(failure)):
        run_sync(sync_state, failing(leaf, failure))

    assert not is_open()
    assert twin_of(leaf) is None


def test_run_async_runs_the_routine_in_a_scope_closed_once_it_returns(async_state: ClientState):
    leaf = new_leaf()
    seen: list[bool] = []

    async def call() -> tuple[Decimal | None, bool, Decimal | None]:
        read_back = await run_async(async_state, pairing(leaf, seen))
        return read_back, is_open(), twin_of(leaf)

    assert asyncio.run(call()) == (TWIN, False, None)
    assert seen == [True]


@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(RuntimeError("synthetic"), id="exception"),
        pytest.param(KeyboardInterrupt(), id="interrupt"),
    ],
)
def test_run_async_closes_its_scope_when_the_routine_raises(
    async_state: ClientState, failure: BaseException
):
    leaf = new_leaf()
    after: list[tuple[bool, Decimal | None]] = []

    async def call() -> None:
        try:
            await run_async(async_state, failing(leaf, failure))
        finally:
            after.append((is_open(), twin_of(leaf)))

    with pytest.raises(type(failure)):
        asyncio.run(call())

    assert after == [(False, None)]


def test_run_async_closes_its_scope_when_its_task_is_cancelled(async_state: ClientState):
    leaf = new_leaf()
    after: list[tuple[bool, Decimal | None]] = []

    def waiting(reached: asyncio.Event) -> Routine[None]:
        pair(leaf, TWIN)
        reached.set()
        yield from wait(3600)

    async def call(reached: asyncio.Event) -> None:
        try:
            await run_async(async_state, waiting(reached))
        finally:
            after.append((is_open(), twin_of(leaf)))

    async def main() -> None:
        reached = asyncio.Event()
        task = asyncio.create_task(call(reached))
        await reached.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())

    assert after == [(False, None)]


# Calls at once and a call inside a call (E-13)


def test_two_threads_calling_at_once_each_see_only_their_own_pairs():
    leaves = (new_leaf(), new_leaf())
    meet = threading.Barrier(2, timeout=10)
    found: dict[int, tuple[Decimal | None, Decimal | None]] = {}

    def checking(mine: int) -> Routine[None]:
        pair(leaves[mine], TWIN)
        meet.wait()
        found[mine] = (twin_of(leaves[mine]), twin_of(leaves[1 - mine]))
        yield from wait(0)

    def call(mine: int) -> None:
        with httpx2.Client() as http:
            run_sync(new_sync_state(http), checking(mine))

    threads = [threading.Thread(target=call, args=(mine,)) for mine in (0, 1)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert found == {0: (TWIN, None), 1: (TWIN, None)}


def test_two_tasks_gathered_each_see_only_their_own_pairs(async_state: ClientState):
    leaves = (new_leaf(), new_leaf())
    record: list[tuple[str, int]] = []
    found: dict[int, tuple[Decimal | None, Decimal | None]] = {}

    def checking(mine: int) -> Routine[None]:
        pair(leaves[mine], TWIN)
        record.append(("paired", mine))
        yield from wait(0)
        record.append(("checked", mine))
        found[mine] = (twin_of(leaves[mine]), twin_of(leaves[1 - mine]))

    async def main() -> None:
        await asyncio.gather(
            run_async(async_state, checking(0)), run_async(async_state, checking(1))
        )

    asyncio.run(main())

    assert record[:2] == [("paired", 0), ("paired", 1)]
    assert found == {0: (TWIN, None), 1: (TWIN, None)}


def test_a_call_inside_a_call_pairs_into_the_outer_scope(sync_state: ClientState):
    leaf = new_leaf()
    found: list[tuple[bool, Decimal | None]] = []

    def inner() -> Routine[None]:
        pair(leaf, TWIN)
        yield from wait(0)

    def outer(call: Callable[[Routine[None]], None]) -> Routine[None]:
        call(inner())
        found.append((is_open(), twin_of(leaf)))
        yield from wait(0)

    def nested(routine: Routine[None]) -> None:
        run_sync(sync_state, routine)

    run_sync(sync_state, outer(nested))

    assert found == [(True, TWIN)]
    assert twin_of(leaf) is None
