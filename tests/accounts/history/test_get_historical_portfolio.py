"""ST-001: the portfolio history of the default account, or of the account asked for.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the whole
list of requests sent.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    LoginRequiredError,
    PortfolioHistoricalSeries,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.accounts.history.support import (
    ACCOUNT_URLS,
    DEFAULT,
    LISTING_REQUEST,
    NUMBERS,
    OTHER,
    history_request,
    listing,
    listing_marking,
    listing_with_null_default_number,
    register_history,
    register_listing,
    sent,
)
from tests.conftest import HttpMock
from tests.request.leak_check import leak_check

pytestmark = pytest.mark.unit

PLANTED = (*NUMBERS, *ACCOUNT_URLS)

INTERVAL_VALUES = "'5minute', '10minute', 'hour', 'day', 'week'"
SPAN_VALUES = "'day', 'week', 'month', '3month', 'year', '5year', 'all'"
BOUNDS_VALUES = "'regular', 'extended', 'trading'"

WITH_AND_WITHOUT_NUMBER = pytest.mark.parametrize(
    "number", [pytest.param({}, id="default"), pytest.param({"account_number": OTHER}, id="given")]
)


# AC-001-1: the default account's history, after the listing


def test_the_defaults_read_the_listing_then_one_history_request(client: Client, http: HttpMock):
    register_listing(http, listing())
    register_history(http, DEFAULT)

    result = client.get_historical_portfolio()

    assert isinstance(result, PortfolioHistoricalSeries)
    assert sent(http) == [
        LISTING_REQUEST,
        (
            "GET",
            "https://api.robinhood.com/portfolios/historicals/910000001/",
            {
                "interval": "hour",
                "span": "week",
                "bounds": "regular",
            },
        ),
    ]


# AC-001-1b and the selection's SD-7: no default, no history request


@pytest.mark.parametrize(
    ("payload", "count_marked"),
    [
        pytest.param(listing_marking(), 0, id="none"),
        pytest.param(listing_marking(DEFAULT, OTHER), 2, id="two"),
    ],
)
def test_an_undeterminable_default_raises_and_sends_no_history_request(
    client: Client, http: HttpMock, payload: dict[str, Any], count_marked: int
):
    register_listing(http, payload)

    with pytest.raises(DefaultAccountError) as raised:
        client.get_historical_portfolio()

    assert (raised.value.listed, raised.value.marked) == (3, count_marked)
    assert sent(http) == [LISTING_REQUEST]


def test_a_default_without_a_number_raises_and_sends_no_history_request(
    client: Client, http: HttpMock
):
    register_listing(http, listing_with_null_default_number())

    with pytest.raises(UnreadableFieldError, match=r"^Account\.account_number: "):
        client.get_historical_portfolio()

    assert sent(http) == [LISTING_REQUEST]


# AC-001-3, AC-001-3b: the account asked for


def test_a_given_number_sends_its_history_request_and_no_listing(client: Client, http: HttpMock):
    register_history(http, OTHER)

    result = client.get_historical_portfolio(account_number=OTHER)

    assert isinstance(result, PortfolioHistoricalSeries)
    assert sent(http) == [history_request(OTHER)]


@pytest.mark.parametrize(
    ("value", "error"),
    [
        pytest.param("", ValueError, id="empty"),
        pytest.param("../orders", ValueError, id="path"),
        pytest.param("AB 12", ValueError, id="space"),
        pytest.param("AB12?x=1", ValueError, id="query"),
        pytest.param(12345, TypeError, id="int"),
    ],
)
def test_a_refused_number_raises_without_its_value_and_sends_nothing(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be ") as raised:
        client.get_historical_portfolio(account_number=value)

    if value != "":
        assert str(value) not in str(raised.value)
    assert http.calls == []


# AC-001-4: every accepted value is sent as given


ACCEPTED = [
    *(
        pytest.param({"interval": value}, id=f"interval-{value}")
        for value in ("5minute", "10minute", "hour", "day", "week")
    ),
    *(
        pytest.param({"span": value}, id=f"span-{value}")
        for value in ("day", "week", "month", "3month", "year", "5year", "all")
    ),
    pytest.param({"bounds": "regular"}, id="bounds-regular"),
    pytest.param({"bounds": "extended", "span": "day"}, id="bounds-extended"),
    pytest.param({"bounds": "trading", "span": "day"}, id="bounds-trading"),
]


@pytest.mark.parametrize("arguments", ACCEPTED)
def test_each_accepted_value_is_sent_as_given(
    client: Client, http: HttpMock, arguments: dict[str, Any]
):
    query = {"interval": "hour", "span": "week", "bounds": "regular", **arguments}
    register_history(http, OTHER, query=query)

    client.get_historical_portfolio(account_number=OTHER, **arguments)

    assert sent(http) == [history_request(OTHER, query)]


# AC-001-4b, AC-001-4c: refused values raise before anything is sent


REFUSED = [
    pytest.param(
        {"interval": None},
        f"interval must be one of {INTERVAL_VALUES}, not None",
        id="interval-None",
    ),
    pytest.param(
        {"interval": "1hour"},
        f"interval must be one of {INTERVAL_VALUES}, not '1hour'",
        id="interval-1hour",
    ),
    pytest.param(
        {"interval": "Hour"},
        f"interval must be one of {INTERVAL_VALUES}, not 'Hour'",
        id="interval-Hour",
    ),
    pytest.param(
        {"interval": 5}, f"interval must be one of {INTERVAL_VALUES}, not 5", id="interval-int"
    ),
    pytest.param({"span": None}, f"span must be one of {SPAN_VALUES}, not None", id="span-None"),
    pytest.param(
        {"span": "1year"}, f"span must be one of {SPAN_VALUES}, not '1year'", id="span-1year"
    ),
    pytest.param(
        {"bounds": None}, f"bounds must be one of {BOUNDS_VALUES}, not None", id="bounds-None"
    ),
    pytest.param(
        {"bounds": "all"}, f"bounds must be one of {BOUNDS_VALUES}, not 'all'", id="bounds-all"
    ),
]


@WITH_AND_WITHOUT_NUMBER
@pytest.mark.parametrize(("arguments", "message"), REFUSED)
def test_a_value_outside_its_list_raises_naming_it_and_sends_nothing(
    client: Client, http: HttpMock, number: dict[str, Any], arguments: dict[str, Any], message: str
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        client.get_historical_portfolio(**number, **arguments)

    assert str(raised.value) == message
    assert http.calls == []


PAIRINGS = [
    pytest.param(
        {"bounds": bounds, **span},
        f"bounds='{bounds}' needs span='day', not span='{shown}'",
        id=f"{bounds}-{shown}",
    )
    for bounds in ("extended", "trading")
    for span, shown in (({}, "week"), ({"span": "all"}, "all"))
]


@WITH_AND_WITHOUT_NUMBER
@pytest.mark.parametrize(("arguments", "message"), PAIRINGS)
def test_day_only_bounds_with_another_span_raise_and_send_nothing(
    client: Client, http: HttpMock, number: dict[str, Any], arguments: dict[str, Any], message: str
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        client.get_historical_portfolio(**number, **arguments)

    assert str(raised.value) == message
    assert http.calls == []


@pytest.mark.parametrize(
    ("arguments", "reported"),
    [
        pytest.param({"interval": "x", "account_number": "../orders"}, "interval", id="number"),
        pytest.param({"interval": "x", "span": "y", "bounds": "z"}, "interval", id="interval"),
        pytest.param({"span": "y", "bounds": "z"}, "span", id="span"),
        pytest.param({"bounds": "z", "span": "y"}, "span", id="span-before-bounds"),
        pytest.param({"interval": "x", "bounds": "extended"}, "interval", id="before-pairing"),
        pytest.param(
            {"bounds": "extended", "account_number": "../orders"}, "bounds=", id="pairing"
        ),
    ],
)
def test_the_first_refusal_in_check_order_is_the_one_raised(
    client: Client, http: HttpMock, arguments: dict[str, Any], reported: str
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the start is compared
        client.get_historical_portfolio(**arguments)

    assert str(raised.value).startswith(reported)
    assert http.calls == []


# AC-001-5: a failing history request raises the request path's exception, once


FAILURES = [
    pytest.param({"status": 404, "json": {"detail": "Not found."}}, RequestRefusedError, id="404"),
    pytest.param({"status": 500}, RequestRefusedError, id="500"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
    pytest.param({"body": "<html>"}, UnexpectedResponseError, id="not-json"),
]


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_a_failing_history_request_raises_after_one_request(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    register_history(http, OTHER, **reply)

    with pytest.raises(error) as raised:
        client.get_historical_portfolio(account_number=OTHER)

    assert type(raised.value) is error
    if "status" in reply:
        assert isinstance(raised.value, RequestRefusedError)
        assert raised.value.status == reply["status"]
    if "json" in reply:
        assert isinstance(raised.value, RequestRefusedError)
        assert raised.value.body == {"detail": "Not found."}
    assert sent(http) == [history_request(OTHER)]


def test_a_404_after_the_listing_raises_with_nothing_sent_after_it(client: Client, http: HttpMock):
    register_listing(http, listing())
    register_history(http, DEFAULT, status=404, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_historical_portfolio()

    assert raised.value.status == 404
    assert sent(http) == [LISTING_REQUEST, history_request(DEFAULT)]


# AC-001-5b: no planted account number or URL in a record or a message


def test_the_defaults_case_leaks_no_account_number(client: Client, http: HttpMock):
    register_listing(http, listing())
    register_history(http, DEFAULT)

    with leak_check(*PLANTED):
        client.get_historical_portfolio()


def test_the_given_number_case_leaks_no_account_number(client: Client, http: HttpMock):
    register_history(http, OTHER)

    with leak_check(*PLANTED):
        client.get_historical_portfolio(account_number=OTHER)


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_the_failure_cases_leak_no_account_number(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    register_listing(http, listing())
    register_history(http, DEFAULT, **reply)

    with pytest.raises(error), leak_check(*PLANTED):
        client.get_historical_portfolio()

    http.reset()
    register_history(http, OTHER, **reply)

    with pytest.raises(error), leak_check(*PLANTED):
        client.get_historical_portfolio(account_number=OTHER)


# Nothing remembered: each call reads the listing again


def test_each_call_reads_the_listing_again_and_follows_a_moved_marker(
    client: Client, http: HttpMock
):
    register_listing(http, listing_marking(DEFAULT))
    register_listing(http, listing_marking(OTHER))
    register_history(http, DEFAULT)
    register_history(http, OTHER)

    client.get_historical_portfolio()
    client.get_historical_portfolio()

    assert sent(http) == [
        LISTING_REQUEST,
        history_request(DEFAULT),
        LISTING_REQUEST,
        history_request(OTHER),
    ]


# The login guard


@WITH_AND_WITHOUT_NUMBER
def test_a_logged_out_client_raises_and_sends_nothing(
    logged_out_client: Client, http: HttpMock, number: dict[str, Any]
):
    with pytest.raises(LoginRequiredError):
        logged_out_client.get_historical_portfolio(**number)

    assert http.calls == []
