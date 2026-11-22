"""The historicals path on both clients: the lookup, then one history request."""

import datetime
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    Client,
    IncompleteResponseError,
    NoTradableChainError,
    OptionNotFoundError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnknownSymbolError,
)
from tests.conftest import HttpMock
from tests.options.positions.fixtures import (
    CONTRACT,
    DEFAULT_HISTORY_QUERY,
    HISTORICALS,
    HISTORY_URL,
    INSTRUMENTS,
    OPTION_INSTRUMENTS,
    answer_history,
    load,
    page,
    sent,
    urls,
)

pytestmark = pytest.mark.unit


def assert_no_history_request(http: HttpMock) -> None:
    for url in urls(http):
        assert not url.startswith(HISTORICALS)
        assert "None" not in url


@pytest.mark.parametrize(
    "expiration", ["2026-01-02", datetime.date(2026, 1, 2)], ids=["str", "date"]
)
def test_the_lookup_then_one_history_request_with_the_defaults(
    client: Client, http: HttpMock, expiration: str | datetime.date
):
    answer_history(http)

    client.get_option_historicals("aapl", expiration, "122.5555", "call")

    assert urls(http) == [INSTRUMENTS, OPTION_INSTRUMENTS, HISTORY_URL]
    assert sent(http)[1][2]["expiration_dates"] == "2026-01-02"
    assert sent(http)[2] == ("GET", HISTORY_URL, DEFAULT_HISTORY_QUERY)


def test_a_3_4_16_call_works_unchanged(client: Client, http: HttpMock):
    answer_history(http)

    client.get_option_historicals(
        "AAPL", "2026-01-02", "122.5555", "call", interval="day", span="year", bounds="regular"
    )

    assert sent(http)[2] == (
        "GET",
        HISTORY_URL,
        {"interval": "day", "span": "year", "bounds": "regular"},
    )


def test_a_repeated_call_sends_new_requests(client: Client, http: HttpMock):
    answer_history(http)

    client.get_option_historicals("AAPL", *CONTRACT)
    client.get_option_historicals("AAPL", *CONTRACT)

    assert len(http.calls) == 6


def test_historicals_run_on_a_client_not_logged_in(logged_out_client: Client, http: HttpMock):
    answer_history(http)

    assert len(logged_out_client.get_option_historicals("AAPL", *CONTRACT)) == 1


# Each lookup failure


def two_matches() -> dict[str, Any]:
    first = load("get_option_historicals", 2)["results"][0]
    second = dict(first, id="0b6b3f7e-2a44-4c1d-9e3a-5f6a7b8c9d0e")
    return page(first, second)


def no_chain() -> dict[str, Any]:
    answer = load("get_option_historicals", 1)
    del answer["results"][0]["tradable_chain_id"]
    return answer


@pytest.mark.parametrize(
    ("instruments", "search", "error"),
    [
        (load("get_option_historicals", 1), page(), OptionNotFoundError),
        (load("get_option_historicals", 1), two_matches(), AmbiguousOptionError),
        (no_chain(), None, NoTradableChainError),
        (page(), None, UnknownSymbolError),
    ],
    ids=["no match", "two matches", "no tradable chain", "unknown symbol"],
)
def test_a_lookup_failure_reaches_the_caller_with_no_history_request(
    instruments: Any, search: Any, error: type[Exception], client: Client, http: HttpMock
):
    http.get(INSTRUMENTS, json=instruments)
    if search is not None:
        http.get(OPTION_INSTRUMENTS, json=search)

    with pytest.raises(error):
        client.get_option_historicals("AAPL", *CONTRACT)

    assert http.calls
    assert_no_history_request(http)


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        (("AAPL", "2026-01-02", 122.5, "call"), TypeError),
        (("AAPL", "2026-01-02", True, "call"), TypeError),
        (("AAPL", "2026-01-02", "abc", "call"), ValueError),
        (("AAPL", "2026-01-02", "122.5555", "both"), ValueError),
        (("AAPL", "2026-1-2", "122.5555", "call"), ValueError),
        (
            ("AAPL", datetime.datetime(2026, 1, 2, 9, 30, tzinfo=datetime.UTC), "122.5555", "call"),
            TypeError,
        ),
        (("  ", "2026-01-02", "122.5555", "call"), ValueError),
    ],
    ids=[
        "float strike",
        "bool strike",
        "unreadable strike",
        "type",
        "date",
        "datetime",
        "blank symbol",
    ],
)
def test_a_lookup_input_refusal_reaches_the_caller_before_any_request(
    arguments: tuple[Any, ...], error: type[Exception], client: Client, http: HttpMock
):
    with pytest.raises(error):
        client.get_option_historicals(*arguments)

    assert http.calls == []


# The id guard


def test_a_found_option_without_an_id_raises_before_the_history_request(
    client: Client, http: HttpMock
):
    found = load("get_option_historicals", 2)["results"][0]
    del found["id"]
    http.get(INSTRUMENTS, json=load("get_option_historicals", 1))
    http.get(OPTION_INSTRUMENTS, json=page(found))

    with pytest.raises(IncompleteResponseError) as raised:
        client.get_option_historicals("aapl", *CONTRACT)

    assert (raised.value.field, raised.value.subject) == ("id", "AAPL")
    assert urls(http) == [INSTRUMENTS, OPTION_INSTRUMENTS]


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "x"}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("slow")}, RequestTimeoutError),
        ({"body": "not json", "headers": {"Content-Type": "text/html"}}, UnexpectedResponseError),
    ],
    ids=["500", "timeout", "not JSON"],
)
def test_a_failed_history_request_raises_the_request_paths_error(
    reply: dict[str, Any], error: type[Exception], client: Client, http: HttpMock
):
    answer_history(http, **reply)

    with pytest.raises(error):
        client.get_option_historicals("AAPL", *CONTRACT)

    assert urls(http)[-1] == HISTORY_URL
