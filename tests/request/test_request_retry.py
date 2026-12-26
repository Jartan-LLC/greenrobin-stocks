"""A GET answered 429 or 503 waits as ``Retry-After`` asks and retries, within the limits.

Waits are read from the run's fake clock; no test sleeps. Limits come from ``settings.py``.
"""

import asyncio
import email.utils
from typing import cast

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, RetryLaterError
from greenrobin_stocks._core import run_async
from greenrobin_stocks._request import paginate, read_document, request
from greenrobin_stocks._request.retry import retry_after_seconds, retry_wait
from greenrobin_stocks._request.settings import BACKOFF, MAX_RETRIES, MAX_RETRY_WAIT
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.harness import FakeClock, HarnessRun, build_client, run_routine
from tests.request.support import API, DOCUMENT, PDF, REFUSAL, URL, GatedClock

pytestmark = pytest.mark.unit

RETRIED = (429, 503)
QUERY_URL = f"{URL}?symbol=AAPL"
DATA = {"ok": True}


def get(client: Client, url: str = URL) -> object:
    return run_routine(client, request(client._state, "GET", url))


def retry_later(client: Client, method: Method = "GET") -> RetryLaterError:
    with pytest.raises(RetryLaterError) as raised:
        run_routine(client, request(client._state, method, URL))
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    return raised.value


def http_date(seconds: float) -> str:
    return email.utils.formatdate(seconds, usegmt=True)


# A 429 with Retry-After: 2 waits 2 seconds, then the same GET again


@pytest.mark.parametrize("status", RETRIED)
def test_a_get_answered_with_retry_after_seconds_waits_then_returns_the_retry(
    harness_run: HarnessRun, client: Client, http: HttpMock, status: int
):
    http.get(QUERY_URL, status=status, headers={"Retry-After": "2"}, json=REFUSAL)
    http.get(QUERY_URL, json=DATA)

    result = run_routine(client, request(client._state, "GET", URL, params={"symbol": "AAPL"}))

    assert result == DATA
    assert harness_run.clock.waits == [2.0]
    assert [str(call.request.url) for call in http.calls] == [QUERY_URL, QUERY_URL]


# A Retry-After date waits until that date


def test_a_retry_after_date_waits_until_it(harness_run: HarnessRun, client: Client, http: HttpMock):
    http.get(URL, status=503, headers={"Retry-After": http_date(harness_run.clock.now() + 3)})
    http.get(URL, json=DATA)

    assert get(client) == DATA
    assert harness_run.clock.waits == [3.0]


# A missing or unreadable Retry-After waits the first backoff step


@pytest.mark.parametrize("header", [None, "soon", "-1", "1.5", ""], ids=repr)
def test_a_missing_or_unreadable_retry_after_waits_the_first_backoff_step(
    harness_run: HarnessRun, client: Client, http: HttpMock, header: str | None
):
    headers = None if header is None else {"Retry-After": header}
    http.get(URL, status=429, headers=headers)
    http.get(URL, json=DATA)

    assert get(client) == DATA
    assert harness_run.clock.waits == [BACKOFF[0]]
    assert BACKOFF[0] > 0


# A zero or past Retry-After retries without waiting


@pytest.mark.parametrize("past", [False, True], ids=["zero", "past-date"])
def test_a_zero_or_past_retry_after_retries_without_waiting(
    harness_run: HarnessRun, client: Client, http: HttpMock, past: bool
):
    header = http_date(harness_run.clock.now() - 60) if past else "0"
    http.get(URL, status=429, headers={"Retry-After": header})
    http.get(URL, json=DATA)

    assert get(client) == DATA
    assert harness_run.clock.waits == []
    assert len(http.calls) == 2


# Answered 429 or 503 every time, the GET gives up within both limits


@pytest.mark.parametrize("status", RETRIED)
def test_a_get_refused_every_time_gives_up_within_the_limits(
    harness_run: HarnessRun, client: Client, http: HttpMock, status: int
):
    for n in range(1, MAX_RETRIES + 2):
        http.get(URL, status=status, headers={"Retry-After": "1"}, json={"attempt": n})

    exc = retry_later(client)

    assert len(http.calls) == MAX_RETRIES + 1
    assert harness_run.clock.waits == [1.0] * MAX_RETRIES
    assert sum(harness_run.clock.waits) <= MAX_RETRY_WAIT
    assert (exc.status, exc.body, exc.retry_after) == (status, {"attempt": MAX_RETRIES + 1}, 1.0)


# A Retry-After longer than the wait left raises at once


@pytest.mark.parametrize(
    ("header", "seconds"), [("600", 600.0), ("9" * 400, float("inf"))], ids=["600", "too-long"]
)
def test_a_retry_after_longer_than_the_total_wait_raises_at_once(
    harness_run: HarnessRun, client: Client, http: HttpMock, header: str, seconds: float
):
    http.get(URL, status=429, headers={"Retry-After": header}, json=REFUSAL)

    exc = retry_later(client)

    assert (exc.status, exc.body, exc.retry_after) == (429, REFUSAL, seconds)
    assert len(http.calls) == 1
    assert harness_run.clock.waits == []


def test_a_retry_after_longer_than_the_wait_left_after_a_retry_raises(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    first = MAX_RETRY_WAIT * 2 / 3
    http.get(URL, status=429, headers={"Retry-After": f"{first:.0f}"})
    http.get(URL, status=429, headers={"Retry-After": f"{first:.0f}"})

    exc = retry_later(client)

    assert harness_run.clock.waits == [round(first)]
    assert len(http.calls) == 2
    assert exc.retry_after == round(first)


# Without a readable Retry-After, the backoff runs and the exception carries no wait


@pytest.mark.parametrize("status", RETRIED)
def test_without_retry_after_the_backoff_runs_and_no_wait_is_carried(
    harness_run: HarnessRun, client: Client, http: HttpMock, status: int
):
    http.get(URL, status=status)

    exc = retry_later(client)

    assert harness_run.clock.waits == list(BACKOFF)
    assert len(http.calls) == len(BACKOFF) + 1
    assert exc.retry_after is None
    assert str(exc).endswith("Robinhood didn't say how long to wait")


# A POST, PATCH or DELETE answered 429 or 503 raises at once, carrying the wait


@pytest.mark.parametrize("status", RETRIED)
@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_a_post_patch_or_delete_answered_429_or_503_raises_at_once_with_the_wait(
    harness_run: HarnessRun, client: Client, http: HttpMock, method: Method, status: int
):
    http.add(method, URL, status=status, headers={"Retry-After": "1"}, json=REFUSAL)

    exc = retry_later(client, method)

    assert (exc.status, exc.retry_after) == (status, 1.0)
    assert len(http.calls) == 1
    assert harness_run.clock.waits == []


# A document read and a later page are retried alone, each with its own budget


def test_a_document_read_answered_429_is_retried(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(DOCUMENT, status=429, headers={"Retry-After": "1"})
    http.get(DOCUMENT, body=PDF)

    assert run_routine(client, read_document(client._state, DOCUMENT)) == PDF
    assert harness_run.clock.waits == [1.0]
    assert len(http.calls) == 2


def test_each_page_is_retried_alone_with_its_own_budget(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    first, second = f"{API}/retried-pages/", f"{API}/retried-pages/?cursor=c2"
    # Each page waits most of the total limit: together they exceed it, alone neither does.
    most = f"{MAX_RETRY_WAIT * 2 / 3:.0f}"
    http.get(first, query={}, status=429, headers={"Retry-After": most})
    http.get(first, query={}, json={"results": [1], "next": second})
    http.get(second, status=503, headers={"Retry-After": most})
    http.get(second, json={"results": [2], "next": None})

    assert run_routine(client, paginate(client._state, first)) == [1, 2]
    assert [str(call.request.url) for call in http.calls] == [first, first, second, second]
    assert harness_run.clock.waits == [float(most)] * 2
    assert sum(harness_run.clock.waits) > MAX_RETRY_WAIT


# The first Retry-After line counts


@pytest.mark.parametrize("kind", ["Client", "AsyncClient"])
def test_only_the_first_retry_after_line_counts(kind: str):
    clock = FakeClock()
    answers = iter(
        [
            httpx2.Response(429, headers=[("Retry-After", "2"), ("Retry-After", "9")]),
            httpx2.Response(200, json=DATA),
        ]
    )

    def handler(_: httpx2.Request) -> httpx2.Response:
        return next(answers)

    if kind == "Client":
        sync_client = build_client(Client, handler=handler, clock=clock)
        assert get(sync_client) == DATA
    else:
        async_client = build_client(AsyncClient, handler=handler, clock=clock)
        assert (
            asyncio.run(run_async(async_client._state, request(async_client._state, "GET", URL)))
            == DATA
        )
    assert clock.waits == [2.0]


# The retry policy's own cases


NOW = 784_111_777.0  # Sun, 06 Nov 1994 08:49:37 GMT, RFC 9110's example


@pytest.mark.parametrize(
    "value",
    [
        "Sun, 06 Nov 1994 08:49:42 GMT",
        "Sunday, 06-Nov-94 08:49:42 GMT",
        "Sun Nov  6 08:49:42 1994",
        "Sun, 06 Nov 1994 08:49:42 -0000",
    ],
    ids=["imf", "rfc850", "asctime", "minus-zero"],
)
def test_each_http_date_form_is_read_against_now(value: str):
    assert retry_after_seconds(value, now=NOW) == 5.0


@pytest.mark.parametrize(
    ("value", "expected"),
    [(" 7 ", 7.0), ("\t0\t", 0.0), ("Sun, 06 Nov 1994 08:49:30 GMT", 0.0), (None, None)],
    ids=["spaces", "tabs", "past", "absent"],
)
def test_surrounding_whitespace_past_dates_and_absence(value: str | None, expected: float | None):
    assert retry_after_seconds(value, now=NOW) == expected


@pytest.mark.parametrize("value", ["soon", "-1", "1.5", "", "²", "1e3", "0x10"])
def test_anything_else_is_unreadable(value: str):
    assert retry_after_seconds(value, now=NOW) is None


def test_the_budget_edge_retries_a_wait_equal_to_the_time_left_and_refuses_a_longer_one():
    left = MAX_RETRY_WAIT - 26.0

    def wait(asked: float) -> float | None:
        return retry_wait(
            method="GET", retries=1, waited=26.0, asked=asked, max_retries=MAX_RETRIES
        )

    assert wait(left) == left
    assert wait(left + 0.5) is None


def test_the_policy_uses_the_backoff_step_of_each_retry_and_stops_after_the_last():
    def wait(retries: int, asked: float | None) -> float | None:
        return retry_wait(
            method="GET", retries=retries, waited=0.0, asked=asked, max_retries=MAX_RETRIES
        )

    assert [wait(n, None) for n in range(MAX_RETRIES)] == list(BACKOFF)
    assert wait(MAX_RETRIES, 0.0) is None


@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_the_policy_never_retries_another_method(method: str):
    assert (
        retry_wait(method=method, retries=0, waited=0.0, asked=0.0, max_retries=MAX_RETRIES) is None
    )


# An AsyncClient's retry wait lets other tasks run


def test_another_task_runs_while_an_async_get_waits_to_retry(http: HttpMock):
    http.get(URL, status=429, headers={"Retry-After": "2"})
    http.get(URL, json=DATA)
    clock = GatedClock()

    async def scenario() -> tuple[object, list[str]]:
        client = build_client(AsyncClient, handler=http.handle)
        client._state.set_clock(clock)
        order: list[str] = []

        async def other() -> None:
            await clock.aentered.wait()
            order.append("other task ran during the wait")
            clock.release()

        try:
            result, _ = await asyncio.wait_for(
                asyncio.gather(
                    run_async(client._state, request(client._state, "GET", URL)), other()
                ),
                5,
            )
        finally:
            await cast("httpx2.AsyncClient", client._state.http).aclose()
        order.append("retry done")
        return result, order

    result, order = asyncio.run(scenario())

    assert result == DATA
    assert order == ["other task ran during the wait", "retry done"]
    assert clock.waits == [2.0]
    assert len(http.calls) == 2
