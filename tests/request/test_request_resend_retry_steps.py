"""The 401 resend and the 429/503 retry: two steps, each driven alone, then composed.

Each step is run alone on a synthetic answer, then ``attempt_with`` runs both around real
sends on the suite mock, on a ``Client`` built with ``max_retries=1`` and a fake clock. The
records compared are the ``greenrobin_stocks`` ones, as ``(logger, level, message)``.
"""

import dataclasses
import logging
from collections.abc import Iterator

import httpx2
import pytest

from greenrobin_stocks import Client, RetryLaterError
from greenrobin_stocks._core import ClientState, Routine, run_sync, set_clock
from greenrobin_stocks._request import attempt_with, build_request, install_session_hook
from greenrobin_stocks._request.attempt import ResendStep, RetryStep, send_following
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, FakeClock
from tests.request.support import REFUSAL, URL, RecordingHook

pytestmark = pytest.mark.unit

LOGGER = "greenrobin_stocks._request.attempt"
DATA = {"ok": True}
RETRY_AFTER = {"Retry-After": "1"}

Record = tuple[str, str, str]


@pytest.fixture(autouse=True)
def _debug(caplog: pytest.LogCaptureFixture) -> None:  # pyright: ignore[reportUnusedFunction]
    caplog.set_level(logging.DEBUG)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def state(http: HttpMock, clock: FakeClock) -> Iterator[ClientState]:
    """A logged-in ``Client``'s state on the suite mock, with ``max_retries=1``."""
    with httpx2.Client(transport=httpx2.MockTransport(http.handle)) as shared:
        client = Client(http_client=shared, max_retries=1)
        client._state.set_header("Authorization", SYNTHETIC_AUTHORIZATION)
        set_clock(client._state, clock)
        yield client._state


def library(caplog: pytest.LogCaptureFixture) -> list[Record]:
    return [
        (r.name, r.levelname, r.getMessage())
        for r in caplog.records
        if r.name.startswith("greenrobin_stocks")
    ]


def sent(status: int) -> Record:
    return (LOGGER, "DEBUG", f"Sent GET {URL}: status {status}")


def resending() -> Record:
    return (LOGGER, "INFO", f"Sending GET {URL} once more after the session hook")


def retrying(status: int, send: int) -> Record:
    return (
        LOGGER,
        "INFO",
        f"Retrying GET {URL} after status {status}: waiting 1 s before send {send}",
    )


def answer(status: int) -> httpx2.Response:
    if status in {429, 503}:
        return httpx2.Response(status, headers=RETRY_AFTER, json=REFUSAL)
    return httpx2.Response(status, json=REFUSAL if status >= 400 else DATA)


REFUSED = httpx2.Request("GET", URL, headers={"Authorization": SYNTHETIC_AUTHORIZATION})


def resend(state: ClientState, step: ResendStep, status: int) -> bool:
    return run_sync(state, step(state, answer(status), REFUSED, method="GET", url=URL))


def retry(state: ClientState, step: RetryStep, status: int, next_send: int) -> bool:
    return run_sync(state, step(state, answer(status), method="GET", url=URL, next_send=next_send))


# Each step holds only its own state


def test_the_resend_step_holds_no_retry_state():
    assert [f.name for f in dataclasses.fields(ResendStep)] == ["hook", "used"]


def test_the_retry_step_holds_no_resend_state():
    assert [f.name for f in dataclasses.fields(RetryStep)] == ["max_retries", "retries", "waited"]


# The resend step alone


def test_the_resend_step_resends_the_first_401_after_one_hook_call(
    caplog: pytest.LogCaptureFixture, state: ClientState, http: HttpMock
):
    hook = RecordingHook(http)
    step = ResendStep(hook)

    assert resend(state, step, 401) is True
    assert hook.records == [("401", SYNTHETIC_AUTHORIZATION)]
    assert library(caplog) == [resending()]
    assert step.used is True


def test_the_resend_step_refuses_a_second_401_without_a_call_or_record(
    caplog: pytest.LogCaptureFixture, state: ClientState, http: HttpMock
):
    hook = RecordingHook(http)
    step = ResendStep(hook)
    resend(state, step, 401)

    assert resend(state, step, 401) is False
    assert hook.records == [("401", SYNTHETIC_AUTHORIZATION)]
    assert library(caplog) == [resending()]


@pytest.mark.parametrize("status", [200, 429, 503])
def test_the_resend_step_leaves_any_other_answer(
    caplog: pytest.LogCaptureFixture, state: ClientState, http: HttpMock, status: int
):
    hook = RecordingHook(http)
    step = ResendStep(hook)

    assert resend(state, step, status) is False
    assert hook.records == []
    assert library(caplog) == []
    assert step.used is False


def test_the_resend_step_with_no_hook_leaves_a_401(
    caplog: pytest.LogCaptureFixture, state: ClientState
):
    step = ResendStep(None)

    assert resend(state, step, 401) is False
    assert library(caplog) == []
    assert step.used is False


# The retry step alone, no hook, max_retries=1


def test_the_retry_step_waits_and_retries_a_429_within_its_budget(
    caplog: pytest.LogCaptureFixture, state: ClientState, clock: FakeClock
):
    step = RetryStep(max_retries=1)

    assert retry(state, step, 429, next_send=2) is True
    assert library(caplog) == [retrying(429, 2)]
    assert clock.waits == [1.0]
    assert (step.retries, step.waited) == (1, 1.0)


def test_the_retry_step_raises_on_a_429_past_its_budget(
    caplog: pytest.LogCaptureFixture, state: ClientState, clock: FakeClock
):
    step = RetryStep(max_retries=1)
    retry(state, step, 429, next_send=2)

    with pytest.raises(RetryLaterError, match=r"^Retry later: GET ") as raised:
        retry(state, step, 429, next_send=3)

    assert raised.value.status == 429
    assert library(caplog) == [retrying(429, 2)]
    assert clock.waits == [1.0]


@pytest.mark.parametrize("status", [200, 401])
def test_the_retry_step_leaves_any_other_answer(
    caplog: pytest.LogCaptureFixture, state: ClientState, clock: FakeClock, status: int
):
    step = RetryStep(max_retries=1)

    assert retry(state, step, status, next_send=2) is False
    assert library(caplog) == []
    assert clock.waits == []
    assert (step.retries, step.waited) == (0, 0.0)


# Both steps composed by attempt_with: the resend and the retries count apart, the budget
# runs across the resend, and the sends are numbered in turn


def get(state: ClientState) -> Routine[httpx2.Response]:
    def build() -> httpx2.Request:
        return build_request(state, "GET", URL, params=None, json=None, data=None)

    return attempt_with(state, "GET", URL, hooked=True, build=build, send=send_following)


def hooked(state: ClientState, http: HttpMock) -> RecordingHook:
    hook = RecordingHook(http)
    install_session_hook(state, hook)
    return hook


def answers(http: HttpMock, *statuses: int) -> None:
    for status in statuses:
        if status == 200:
            http.get(URL, json=DATA)
        elif status == 401:
            http.get(URL, status=status, json=REFUSAL)
        else:
            http.get(URL, status=status, headers=RETRY_AFTER, json=REFUSAL)


def test_a_401_then_a_429_are_resent_then_retried(
    caplog: pytest.LogCaptureFixture, state: ClientState, http: HttpMock, clock: FakeClock
):
    hook = hooked(state, http)
    answers(http, 401, 429, 200)

    response = run_sync(state, get(state))

    assert (response.status_code, response.json()) == (200, DATA)
    assert len(http.calls) == 3
    assert hook.records == [
        ("before", 0),
        ("401", SYNTHETIC_AUTHORIZATION),
        ("before", 1),
        ("before", 2),
    ]
    assert library(caplog) == [
        sent(401),
        resending(),
        sent(429),
        retrying(429, 3),
        sent(200),
    ]
    assert clock.waits == [1.0]


def test_a_429_then_a_401_are_retried_then_resent(
    caplog: pytest.LogCaptureFixture, state: ClientState, http: HttpMock, clock: FakeClock
):
    hook = hooked(state, http)
    answers(http, 429, 401, 200)

    response = run_sync(state, get(state))

    assert (response.status_code, response.json()) == (200, DATA)
    assert len(http.calls) == 3
    assert hook.records == [
        ("before", 0),
        ("before", 1),
        ("401", SYNTHETIC_AUTHORIZATION),
        ("before", 2),
    ]
    assert library(caplog) == [
        sent(429),
        retrying(429, 2),
        sent(401),
        resending(),
        sent(200),
    ]
    assert clock.waits == [1.0]


def test_the_resend_does_not_reset_the_retry_budget(
    caplog: pytest.LogCaptureFixture, state: ClientState, http: HttpMock, clock: FakeClock
):
    hook = hooked(state, http)
    answers(http, 429, 401, 429)

    with pytest.raises(RetryLaterError, match=r"^Retry later: GET ") as raised:
        run_sync(state, get(state))

    assert raised.value.status == 429
    assert len(http.calls) == 3
    assert hook.records == [
        ("before", 0),
        ("before", 1),
        ("401", SYNTHETIC_AUTHORIZATION),
        ("before", 2),
    ]
    assert library(caplog) == [
        sent(429),
        retrying(429, 2),
        sent(401),
        resending(),
        sent(429),
    ]
    assert clock.waits == [1.0]
