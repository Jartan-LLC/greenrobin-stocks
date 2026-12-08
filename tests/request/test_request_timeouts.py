"""Every request's waits bounded: the default, a client's ``timeout=``, a caller's own bounds.

The bound rides on each request as httpx2's ``timeout`` extension, which the suite mock
records; expected values come from ``settings.py``'s constants, never literals.
"""

import inspect
import math

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._request.settings import (
    BACKOFF,
    BACKOFF_TEXT,
    CLIENT_DOC,
    DEFAULT_TIMEOUT,
    MAX_RETRIES,
    MAX_RETRY_WAIT,
)
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.request.support import (
    KIND_COUNT,
    URL,
    caller_http,
    close_http,
    every_kind,
    get,
    register_every_kind,
    run_built,
)

pytestmark = pytest.mark.unit

WAITS = ("connect", "read", "write", "pool")


def bounded(seconds: float) -> dict[str, float]:
    return dict.fromkeys(WAITS, seconds)


def recorded_bounds(http: HttpMock) -> list[object]:
    return [call.request.extensions["timeout"] for call in http.calls]


def timeout_entry(cls: type[Client | AsyncClient]) -> str:
    doc = inspect.getdoc(cls.__init__) or ""
    return " ".join(doc.split("timeout:")[1].split("session_path:")[0].split())


# Every request kind is bounded by the default, which the reference entry states


def test_every_request_kind_on_the_harness_client_is_bounded_by_the_default(
    client: Client, http: HttpMock
):
    register_every_kind(http)

    client._run(every_kind(client._state))

    assert recorded_bounds(http) == [bounded(DEFAULT_TIMEOUT)] * KIND_COUNT


def test_every_request_kind_on_a_clients_own_httpx2_client_is_bounded_by_the_default(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    register_every_kind(http)

    run_built(harness_run.kind, every_kind, own=True)

    assert recorded_bounds(http) == [bounded(DEFAULT_TIMEOUT)] * KIND_COUNT


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_timeout_entry_states_the_default_in_seconds(cls: type[Client | AsyncClient]):
    entry = timeout_entry(cls)

    assert entry.startswith("The client's request timeout, in seconds.")
    assert f"{DEFAULT_TIMEOUT:g} seconds each by default" in entry
    assert "{" not in entry


# A client's timeout= bounds all four waits of every request kind


@pytest.mark.parametrize("seconds", [5, 0.5])
def test_a_clients_timeout_bounds_every_wait_of_every_kind(
    harness_run: HarnessRun, client: Client, http: HttpMock, seconds: float
):
    register_every_kind(http)

    run_built(harness_run.kind, every_kind, own=True, timeout=seconds)

    assert recorded_bounds(http) == [bounded(float(seconds))] * KIND_COUNT


# Two clients on one httpx2 client keep their own timeouts


def test_two_clients_sharing_an_httpx2_client_keep_their_own_timeouts(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(URL, json={})
    shared = caller_http(harness_run.kind)
    try:
        for seconds in (5, 7, 5):
            run_built(harness_run.kind, get(), own=False, timeout=seconds, http_client=shared)
        assert shared.timeout == httpx2.Timeout(5.0)  # httpx2's default, untouched
    finally:
        close_http(shared)

    assert recorded_bounds(http) == [bounded(5.0), bounded(7.0), bounded(5.0)]


# A timeout that isn't a positive, finite number is refused at build


@pytest.mark.parametrize(
    ("value", "named"),
    [(0, "0"), (-1, "-1"), (float("nan"), "nan"), (math.inf, "inf"), (10**400, "too large")],
    ids=["zero", "negative", "nan", "infinity", "huge-int"],
)
@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_a_timeout_out_of_range_is_refused_with_value_error(
    cls: type[Client | AsyncClient], http: HttpMock, value: float, named: str
):
    with pytest.raises(
        ValueError, match=r"^timeout must be a positive number of seconds"
    ) as raised:
        cls(timeout=value)

    assert named in str(raised.value)
    assert http.calls == []


@pytest.mark.parametrize(
    ("value", "named"), [("5", "str"), (True, "bool"), (None, "NoneType")], ids=str
)
@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_a_timeout_that_isnt_a_number_is_refused_with_type_error(
    cls: type[Client | AsyncClient], http: HttpMock, value: object, named: str
):
    with pytest.raises(TypeError, match=r"^timeout must be a positive number of seconds") as raised:
        cls(timeout=value)  # pyright: ignore[reportArgumentType]

    assert str(raised.value).endswith(f"not {named}")
    assert http.calls == []


# A caller-built http_client keeps its bounds unless timeout= is passed


@pytest.mark.parametrize(
    ("bounds", "expected"),
    [
        (httpx2.Timeout(3.0), bounded(3.0)),
        (httpx2.Timeout(3.0, read=None), {**bounded(3.0), "read": DEFAULT_TIMEOUT}),
        (httpx2.Timeout(None), bounded(DEFAULT_TIMEOUT)),
    ],
    ids=["all-bounded", "read-unbounded", "unbounded"],
)
def test_a_caller_built_client_keeps_its_bounds_and_gets_the_default_for_the_rest(
    harness_run: HarnessRun,
    client: Client,
    http: HttpMock,
    bounds: httpx2.Timeout,
    expected: dict[str, float],
):
    http.get(URL, json={})
    caller = caller_http(harness_run.kind, timeout=bounds)
    try:
        run_built(harness_run.kind, get(), own=False, http_client=caller)
        assert caller.timeout == bounds
    finally:
        close_http(caller)

    assert recorded_bounds(http) == [expected]


@pytest.mark.parametrize("seconds", [5, DEFAULT_TIMEOUT])
def test_a_passed_timeout_overrides_a_caller_built_clients_bounds(
    harness_run: HarnessRun, client: Client, http: HttpMock, seconds: float
):
    http.get(URL, json={})
    caller = caller_http(harness_run.kind, timeout=3)
    try:
        run_built(harness_run.kind, get(), own=False, timeout=seconds, http_client=caller)
        assert caller.timeout == httpx2.Timeout(3)
    finally:
        close_http(caller)

    assert recorded_bounds(http) == [bounded(float(seconds))]


# Both clients' docstrings state the request rules, written from the constants


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_client_docstrings_state_the_request_rules_from_the_constants(
    cls: type[Client | AsyncClient],
):
    doc = inspect.getdoc(cls) or ""
    flat = " ".join(doc.split())

    assert CLIENT_DOC in doc
    for stated in (
        f"{DEFAULT_TIMEOUT:g} seconds each by default",
        f"at most ``max_retries`` times ({MAX_RETRIES} by default; ``0`` turns retrying off)"
        f" and {MAX_RETRY_WAIT:g} seconds of waiting",
        f"it waits {BACKOFF_TEXT} seconds in turn",
        f"then {BACKOFF[-1]:g} seconds before each later retry",
        "``RetryLaterError``",
        "A POST, PATCH or DELETE is sent once",
        "answered 401 is sent once more",
        "``greenrobin-stocks/<version>``",
    ):
        assert stated in flat, stated
    assert "{" not in doc
    assert "\n    " not in doc
