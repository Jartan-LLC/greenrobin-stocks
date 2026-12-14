"""Per-client state: headers, the slot-state registry, the login flag and the clock."""

import asyncio
import time
from dataclasses import dataclass

import httpx2
import pytest

from greenrobin_stocks._core import (
    DEFAULT_HEADERS,
    ClientState,
    SystemClock,
    new_async_state,
    new_sync_state,
    set_clock,
    set_logged_in,
)

pytestmark = pytest.mark.unit


@dataclass
class SlotState:
    value: int


@dataclass
class OtherSlotState:
    value: str


class FakeClock:
    def now(self) -> float:
        return 1.0

    def sleep(self, seconds: float) -> None:
        pass

    async def asleep(self, seconds: float) -> None:
        pass


@pytest.fixture(params=["sync", "async"])
def state(request: pytest.FixtureRequest) -> ClientState:
    return new_sync_state(None) if request.param == "sync" else new_async_state(None)


# Headers


def test_headers_start_as_the_default_package_headers(state: ClientState):
    headers = state.headers()

    assert len(headers) == len(DEFAULT_HEADERS)
    for name, value in DEFAULT_HEADERS.items():
        assert headers[name] == value


def test_a_header_set_replaces_one_of_the_same_name_whatever_its_case(state: ClientState):
    state.set_header("Authorization", "Bearer one")
    state.set_header("authorization", "Bearer two")

    assert state.headers().get_list("Authorization") == ["Bearer two"]


def test_a_header_removed_is_gone_and_removing_an_absent_one_does_nothing(state: ClientState):
    state.remove_header("Origin")
    state.remove_header("X-Never-Set")

    headers = state.headers()
    assert "Origin" not in headers
    assert len(headers) == len(DEFAULT_HEADERS) - 1


def test_headers_are_a_snapshot_changed_neither_by_later_sets_nor_by_their_reader(
    state: ClientState,
):
    snapshot = state.headers()
    state.set_header("X-Later", "1")
    snapshot["X-Reader"] = "2"

    assert "X-Later" not in snapshot
    assert state.headers()["X-Later"] == "1"
    assert "X-Reader" not in state.headers()


def test_headers_are_never_set_on_the_httpx2_client(state: ClientState):
    state.set_header("Authorization", "Bearer synthetic")

    assert "Authorization" not in state.http.headers
    assert "X-Robinhood-API-Version" not in state.http.headers


# The httpx2 client


def test_an_own_httpx2_client_follows_redirects_and_sets_no_timeout():
    sync, async_ = new_sync_state(None), new_async_state(None)

    assert isinstance(sync.http, httpx2.Client)
    assert isinstance(async_.http, httpx2.AsyncClient)
    for state in (sync, async_):
        assert state.owns_http
        assert state.http.follow_redirects
        assert state.http.timeout == httpx2.Timeout(None)


def test_a_caller_built_httpx2_client_is_used_as_given():
    caller = httpx2.Client(headers={"X-Caller": "c"}, timeout=3)
    async_caller = httpx2.AsyncClient()

    sync, async_ = new_sync_state(caller), new_async_state(async_caller)

    assert sync.http is caller
    assert async_.http is async_caller
    assert not sync.owns_http
    assert not async_.owns_http
    assert dict(caller.headers)["x-caller"] == "c"
    assert caller.timeout == httpx2.Timeout(3)
    assert not caller.follow_redirects


# Slot-state registry


def test_a_registered_slot_state_reads_back_by_its_class(state: ClientState):
    slot, other = SlotState(1), OtherSlotState("x")
    state.register(slot)
    state.register(other)

    assert state.get(SlotState) is slot
    assert state.get(OtherSlotState) is other


def test_a_second_registration_of_one_class_raises_naming_it(state: ClientState):
    state.register(SlotState(1))

    with pytest.raises(ValueError, match="SlotState"):
        state.register(SlotState(2))
    assert state.get(SlotState).value == 1


def test_reading_an_unregistered_class_raises_naming_it(state: ClientState):
    state.register(SlotState(1))

    with pytest.raises(LookupError, match="OtherSlotState"):
        state.get(OtherSlotState)


def test_each_state_has_its_own_registry():
    first, second = new_sync_state(None), new_sync_state(None)
    first.register(SlotState(1))

    second.register(SlotState(2))

    assert first.get(SlotState).value == 1
    assert second.get(SlotState).value == 2


# Login flag and clock


def test_a_state_starts_logged_out_and_set_logged_in_changes_only_that_state():
    first, second = new_sync_state(None), new_async_state(None)
    assert not first.logged_in

    set_logged_in(first, True)

    assert first.logged_in
    assert not second.logged_in
    set_logged_in(first, False)
    assert not first.logged_in


def test_a_state_starts_on_the_system_clock_and_set_clock_replaces_only_its_own():
    first, second = new_sync_state(None), new_sync_state(None)
    assert isinstance(first.clock, SystemClock)
    fake = FakeClock()

    set_clock(first, fake)

    assert first.clock is fake
    assert isinstance(second.clock, SystemClock)


def test_the_set_logged_in_method_changes_only_its_own_state(state: ClientState):
    other = new_sync_state(None)

    state.set_logged_in(True)

    assert state.logged_in
    assert not other.logged_in
    state.set_logged_in(False)
    assert not state.logged_in


def test_the_set_clock_method_replaces_only_its_own_clock(state: ClientState):
    other = new_sync_state(None)
    fake = FakeClock()

    state.set_clock(fake)

    assert state.clock is fake
    assert isinstance(other.clock, SystemClock)


def test_the_system_clock_reads_the_wall_clock_and_treats_a_negative_wait_as_zero():
    clock = SystemClock()
    before = time.time()

    now = clock.now()
    clock.sleep(-1)
    asyncio.run(clock.asleep(-1))

    assert before <= now <= time.time()
