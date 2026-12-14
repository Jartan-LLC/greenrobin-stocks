"""Each client's ``max_retries``: checked when built, kept per client, read by the GET retry.

The cases build their clients themselves, on one caller-built httpx2 client over the suite
mock, each with its own fake clock, so waits are read from the clock and no test sleeps.
Limits come from ``settings.py``, never literals.
"""

import asyncio
import inspect
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, RetryLaterError
from greenrobin_stocks._core import ClientState, Routine, run_async, run_sync
from greenrobin_stocks._request import request
from greenrobin_stocks._request.retry import retry_wait
from greenrobin_stocks._request.settings import (
    BACKOFF,
    BACKOFF_TEXT,
    CLIENT_DOC,
    MAX_RETRIES,
    MAX_RETRIES_DOC,
    MAX_RETRIES_LIMIT,
    MAX_RETRY_WAIT,
    RequestSettings,
)
from greenrobin_stocks._request.values import JSONValue, Method
from tests.conftest import HttpMock
from tests.harness import CLIENT_KINDS, FakeClock
from tests.request.support import JSON_PAYLOAD, REFUSAL, URL

pytestmark = pytest.mark.unit

CLIENTS = [Client, AsyncClient]
RETRIED = (429, 503)
DATA = {"ok": True}
MESSAGE_START = "max_retries must be a whole number of retries, 0 or more"
# The step before every retry past the backoff's own steps.
LAST_STEP = BACKOFF[-1]

Make = Callable[[ClientState], Routine[object]]


class Outcome:
    """What one client's routine gave: its result or the ``RetryLaterError`` it raised."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.result: object = None
        self.raised: RetryLaterError | None = None
        self.sends = 0


def run_clients(
    kind: str, http: HttpMock, settings: Sequence[Mapping[str, Any]], make: Make
) -> list[Outcome]:
    """Build one client of ``kind`` per entry of ``settings``, all sharing one httpx2 client.

    Every client is built before any runs, then each runs ``make`` in turn on its own fake
    clock, counting the requests the mock received during its run.
    """
    outcomes = [Outcome(FakeClock()) for _ in settings]
    if kind == "Client":
        with httpx2.Client(transport=httpx2.MockTransport(http.handle)) as shared:
            clients = [Client(http_client=shared, **each) for each in settings]
            for client, outcome in zip(clients, outcomes, strict=True):
                client._state.set_clock(outcome.clock)
                before = len(http.calls)
                try:
                    outcome.result = run_sync(client._state, make(client._state))
                except RetryLaterError as exc:
                    outcome.raised = exc
                outcome.sends = len(http.calls) - before
        return outcomes

    async def run_each() -> None:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(http.handle)) as shared:
            clients = [AsyncClient(http_client=shared, **each) for each in settings]
            for client, outcome in zip(clients, outcomes, strict=True):
                client._state.set_clock(outcome.clock)
                before = len(http.calls)
                try:
                    outcome.result = await run_async(client._state, make(client._state))
                except RetryLaterError as exc:
                    outcome.raised = exc
                outcome.sends = len(http.calls) - before

    asyncio.run(run_each())
    return outcomes


def run_one(kind: str, http: HttpMock, make: Make, **settings: Any) -> Outcome:
    [outcome] = run_clients(kind, http, [settings], make)
    return outcome


def send(method: Method) -> Make:
    body: JSONValue | None = JSON_PAYLOAD if method in {"POST", "PATCH"} else None

    def make(state: ClientState) -> Routine[object]:
        return request(state, method, URL, json=body)

    return make


GET = send("GET")


def close(client: Client | AsyncClient) -> None:
    if isinstance(client, AsyncClient):
        asyncio.run(client.close())
    else:
        client.close()


# The setting: keyword-only, the default MAX_RETRIES, stored on the client's own state


@pytest.mark.parametrize("cls", CLIENTS)
def test_max_retries_is_keyword_only_and_defaults_to_max_retries(cls: type[Client | AsyncClient]):
    parameter = inspect.signature(cls).parameters["max_retries"]

    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
    assert type(parameter.default) is int
    assert parameter.default == MAX_RETRIES


@pytest.mark.parametrize("cls", CLIENTS)
def test_each_client_stores_its_max_retries_in_its_request_settings(
    cls: type[Client | AsyncClient],
):
    default, zero, five = cls(), cls(max_retries=0), cls(max_retries=5)

    try:
        assert [c._state.get(RequestSettings).max_retries for c in (default, zero, five)] == [
            MAX_RETRIES,
            0,
            5,
        ]
    finally:
        for client in (default, zero, five):
            close(client)


# Refused when built, as timeout is: TypeError for a non-int (a bool included), ValueError below 0
# or above MAX_RETRIES_LIMIT


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("value", [True, False, "3", 3.0, None], ids=repr)
def test_a_max_retries_that_is_not_an_int_raises_type_error(
    cls: type[Client | AsyncClient], http: HttpMock, value: object
):
    with pytest.raises(TypeError) as raised:
        cls(max_retries=value)  # pyright: ignore[reportArgumentType] -- the refused value

    assert str(raised.value) == f"{MESSAGE_START}, not {type(value).__name__}"
    assert http.calls == []


@pytest.mark.parametrize("cls", CLIENTS)
def test_a_negative_max_retries_raises_value_error_naming_it(
    cls: type[Client | AsyncClient], http: HttpMock
):
    with pytest.raises(ValueError, match="max_retries") as raised:
        cls(max_retries=-1)

    assert str(raised.value) == f"{MESSAGE_START}, not -1"
    assert http.calls == []


@pytest.mark.parametrize("cls", CLIENTS)
def test_max_retries_above_the_limit_is_refused(cls: type[Client | AsyncClient], http: HttpMock):
    above = MAX_RETRIES_LIMIT + 1

    with pytest.raises(ValueError, match="max_retries") as raised:
        cls(max_retries=above)

    assert str(raised.value) == f"max_retries must be at most {MAX_RETRIES_LIMIT}, not {above}"
    assert http.calls == []


@pytest.mark.parametrize("cls", CLIENTS)
def test_max_retries_at_the_limit_is_accepted(cls: type[Client | AsyncClient]):
    assert MAX_RETRIES_LIMIT == 10  # the goal's value, revisable

    client = cls(max_retries=MAX_RETRIES_LIMIT)

    try:
        assert client._state.get(RequestSettings).max_retries == MAX_RETRIES_LIMIT
    finally:
        close(client)


@pytest.mark.parametrize("cls", CLIENTS)
def test_timeout_is_checked_before_max_retries(cls: type[Client | AsyncClient]):
    with pytest.raises(ValueError, match=r"^timeout must be"):
        cls(timeout=0, max_retries=-1)


# max_retries=0: a GET answered 429 or 503 is sent once


@pytest.mark.parametrize("kind", CLIENT_KINDS)
@pytest.mark.parametrize("status", RETRIED)
def test_with_no_retries_a_refused_get_is_sent_once(kind: str, http: HttpMock, status: int):
    http.get(URL, status=status, json=REFUSAL)

    outcome = run_one(kind, http, GET, max_retries=0)

    assert outcome.raised is not None
    assert (outcome.raised.status, outcome.raised.body) == (status, REFUSAL)
    assert outcome.sends == 1
    assert outcome.clock.waits == []


# More retries than the backoff has steps: the last step repeats, within the total wait


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_five_retries_wait_the_backoff_then_its_last_step(kind: str, http: HttpMock):
    http.get(URL, status=429, json=REFUSAL)

    outcome = run_one(kind, http, GET, max_retries=5)

    assert outcome.raised is not None
    assert outcome.sends == 5 + 1
    assert outcome.clock.waits == [*BACKOFF, LAST_STEP, LAST_STEP]
    assert outcome.raised.retry_after is None


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_a_get_answered_on_its_fourth_send_returns_the_answer(kind: str, http: HttpMock):
    for _ in range(3):
        http.get(URL, status=429, json=REFUSAL)
    http.get(URL, json=DATA)

    outcome = run_one(kind, http, GET, max_retries=5)

    assert outcome.raised is None
    assert outcome.result == DATA
    assert outcome.sends == 4
    assert outcome.clock.waits == [*BACKOFF]


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_many_retries_stop_at_the_total_wait(kind: str, http: HttpMock):
    http.get(URL, status=503, json=REFUSAL)

    outcome = run_one(kind, http, GET, max_retries=MAX_RETRIES_LIMIT)

    waits = outcome.clock.waits
    fitting_last_steps = int((MAX_RETRY_WAIT - sum(BACKOFF)) // LAST_STEP)
    assert len(waits) < MAX_RETRIES_LIMIT
    assert outcome.raised is not None
    assert waits == [*BACKOFF, *[LAST_STEP] * fitting_last_steps]
    assert outcome.sends == len(waits) + 1
    assert sum(waits) <= MAX_RETRY_WAIT < sum(waits) + LAST_STEP


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_a_retry_after_of_zero_stops_at_max_retries(kind: str, http: HttpMock):
    http.get(URL, status=429, headers={"Retry-After": "0"}, json=REFUSAL)

    outcome = run_one(kind, http, GET, max_retries=10)

    assert outcome.raised is not None
    assert outcome.sends == 10 + 1
    assert sum(outcome.clock.waits) == 0


# Only a GET is retried, whatever max_retries says


@pytest.mark.parametrize("kind", CLIENT_KINDS)
@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_a_post_patch_or_delete_is_sent_once_with_retries_allowed(
    kind: str, http: HttpMock, method: Method
):
    http.add(method, URL, status=429, headers={"Retry-After": "1"}, json=REFUSAL)

    outcome = run_one(kind, http, send(method), max_retries=5)

    assert outcome.raised is not None
    assert outcome.raised.retry_after == 1.0
    assert outcome.sends == 1
    assert outcome.clock.waits == []


# Per client: clients sharing one httpx2 client keep their own max_retries


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_clients_sharing_an_httpx2_client_keep_their_own_max_retries(kind: str, http: HttpMock):
    http.get(URL, status=429, json=REFUSAL)

    none, two, default = run_clients(kind, http, [{"max_retries": 0}, {"max_retries": 2}, {}], GET)

    assert (none.sends, none.clock.waits) == (1, [])
    assert (two.sends, two.clock.waits) == (3, [*BACKOFF[:2]])
    assert (default.sends, default.clock.waits) == (MAX_RETRIES + 1, [*BACKOFF[:MAX_RETRIES]])
    assert all(outcome.raised is not None for outcome in (none, two, default))


# The policy itself


def test_retry_wait_gives_up_at_once_with_no_retries():
    assert retry_wait(method="GET", retries=0, waited=0.0, asked=None, max_retries=0) is None


def test_retry_wait_repeats_the_last_step_up_to_max_retries():
    def step(retries: int) -> float | None:
        return retry_wait(method="GET", retries=retries, waited=0.0, asked=None, max_retries=6)

    assert [step(retries) for retries in range(6)] == [*BACKOFF, *[LAST_STEP] * 3]
    assert step(6) is None


# The docs: the fragment states the retry rule from the constants, and the rest point to it


def numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def test_the_max_retries_fragment_states_the_rule_from_the_constants():
    assert MAX_RETRIES_DOC.startswith(" ")
    assert "\n" not in MAX_RETRIES_DOC
    assert "{" not in MAX_RETRIES_DOC
    stated = numbers(MAX_RETRIES_DOC)
    for constant in (*RETRIED, MAX_RETRIES, MAX_RETRIES_LIMIT, MAX_RETRY_WAIT, *BACKOFF):
        assert f"{constant:g}" in stated, constant
    assert "``Retry-After``" in MAX_RETRIES_DOC
    assert "GET" in MAX_RETRIES_DOC


def test_the_backoff_is_stated_in_the_fragment_only():
    assert BACKOFF_TEXT in MAX_RETRIES_DOC
    assert BACKOFF_TEXT not in " ".join(CLIENT_DOC.split())


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_constructors_document_max_retries(cls: type[Client | AsyncClient]):
    doc = inspect.getdoc(cls.__init__) or ""

    assert f"max_retries: The client's retry limit.{MAX_RETRIES_DOC}" in doc
    assert "{" not in doc


@pytest.mark.parametrize("cls", CLIENTS)
def test_the_client_docstrings_point_to_max_retries(cls: type[Client | AsyncClient]):
    doc = inspect.getdoc(cls) or ""

    assert CLIENT_DOC in doc
    assert "``max_retries``" in CLIENT_DOC
    assert "``RetryLaterError``" in CLIENT_DOC
