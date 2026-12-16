"""The tradable-option search on both clients: ``find_tradable_options``.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent.
"""

import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    OptionInstrument,
    RequestRefusedError,
    UnexpectedResponseError,
)
from tests.conftest import HttpMock
from tests.options.lookups.fixtures import (
    CHAIN_REQUEST,
    CHAIN_URL,
    CONTRACT,
    CONTRACT_QUERY,
    INSTRUMENT_REQUEST,
    OPTION_ID,
    OPTION_INSTRUMENTS,
    OPTION_URL,
    OTHER_OPTION_ID,
    PAGE_2,
    SEARCH_OPTION_ID,
    SEARCH_QUERY,
    answer_instrument,
    chain,
    empty_page,
    load,
    option,
    option_page,
    other_option,
    page,
    search_page,
    sent,
)

pytestmark = pytest.mark.unit


def search_request(query: dict[str, str]) -> tuple[str, str, dict[str, str]]:
    return ("GET", OPTION_INSTRUMENTS, query)


def test_a_symbols_tradable_options_are_read_with_two_requests(client: Client, http: HttpMock):
    answer_instrument(http, json=load("find_tradable_options"))
    http.get(OPTION_INSTRUMENTS, json=search_page())

    found = client.find_tradable_options("aapl")

    assert [type(o) for o in found] == [OptionInstrument]
    assert [o.id for o in found] == [SEARCH_OPTION_ID]
    assert sent(http) == [INSTRUMENT_REQUEST, search_request(SEARCH_QUERY)]


def test_every_page_is_read_in_page_order(client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, query=SEARCH_QUERY, json=page(option(), link=PAGE_2))
    http.get(PAGE_2, json=page(other_option()))

    found = client.find_tradable_options("AAPL")

    assert [o.id for o in found] == [OPTION_ID, other_option()["id"]]
    assert sent(http) == [
        INSTRUMENT_REQUEST,
        search_request(SEARCH_QUERY),
        ("GET", OPTION_INSTRUMENTS, {"cursor": "c2"}),
    ]


# Each filter, the field it checks, and a value of that field it doesn't accept.
FILTERS = [
    ({"expiration_date": "2026-01-02"}, "expiration_date", "2026-01-09"),
    ({"expiration_date": datetime.date(2026, 1, 2)}, "expiration_date", "2026-01-09"),
    ({"strike_price": "122.5555"}, "strike_price", "125.0000"),
    ({"option_type": "call"}, "type", "put"),
]
FILTER_IDS = ["date", "date-object", "strike", "type"]


@pytest.mark.parametrize(("arguments", "field", "other_value"), FILTERS, ids=FILTER_IDS)
def test_a_result_of_another_value_than_a_filter_is_dropped(
    client: Client, http: HttpMock, arguments: dict[str, Any], field: str, other_value: str
):
    answer_instrument(http)
    differs = other_option(**{field: other_value})
    http.get(OPTION_INSTRUMENTS, json=page(differs, option()))

    found = client.find_tradable_options("AAPL", **arguments)

    assert [o.id for o in found] == [OPTION_ID]


@pytest.mark.parametrize(
    ("arguments", "field"), [(arguments, field) for arguments, field, _ in FILTERS], ids=FILTER_IDS
)
def test_a_result_lacking_a_filtered_field_is_dropped(
    client: Client, http: HttpMock, arguments: dict[str, Any], field: str
):
    answer_instrument(http)
    lacking = other_option()
    del lacking[field]
    http.get(OPTION_INSTRUMENTS, json=page(option(), lacking))

    found = client.find_tradable_options("AAPL", **arguments)

    assert [o.id for o in found] == [OPTION_ID]


def test_a_strike_of_the_same_value_in_another_form_is_kept(client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=page(option(), other_option(strike_price="122.55550000")))

    found = client.find_tradable_options("AAPL", strike_price="122.5555")

    assert [o.id for o in found] == [OPTION_ID, OTHER_OPTION_ID]


def test_the_three_filters_are_sent_as_query_values(client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=option_page())

    client.find_tradable_options(
        "AAPL", expiration_date="2026-01-02", strike_price=Decimal("122.5555"), option_type="call"
    )

    assert sent(http) == [INSTRUMENT_REQUEST, search_request(CONTRACT_QUERY)]


@pytest.mark.parametrize(("given", "written"), [("122.5555", "122.5555"), (122, "122")])
def test_a_strike_is_sent_as_its_plain_decimal_string(
    client: Client, http: HttpMock, given: object, written: str
):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=empty_page())

    client.find_tradable_options("AAPL", strike_price=given)  # pyright: ignore[reportArgumentType]

    assert sent(http)[1] == search_request({**SEARCH_QUERY, "strike_price": written})


@pytest.mark.parametrize(
    ("arguments", "key", "value"),
    [
        ({"expiration_date": "2026-01-02"}, "expiration_dates", "2026-01-02"),
        ({"expiration_date": datetime.date(2026, 1, 2)}, "expiration_dates", "2026-01-02"),
        ({"strike_price": "1.50"}, "strike_price", "1.50"),
        ({"option_type": " PUT "}, "type", "put"),
    ],
    ids=["date", "date-object", "strike", "type"],
)
def test_each_filter_alone_sends_only_its_key(
    client: Client, http: HttpMock, arguments: dict[str, Any], key: str, value: str
):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=empty_page())

    client.find_tradable_options("AAPL", **arguments)

    assert sent(http)[1] == search_request({**SEARCH_QUERY, key: value})


def test_a_search_matching_nothing_returns_an_empty_list(client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=empty_page())

    assert client.find_tradable_options("AAPL") == []
    assert len(http.calls) == 2


@pytest.mark.parametrize(
    ("second", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"json": {"next": None}}, UnexpectedResponseError),
    ],
    ids=["500", "no-results"],
)
def test_a_failing_later_page_raises_and_returns_no_list(
    client: Client, http: HttpMock, second: dict[str, Any], error: type[Exception]
):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, query=SEARCH_QUERY, json=page(option(), link=PAGE_2))
    http.get(PAGE_2, **second)

    with pytest.raises(error):
        client.find_tradable_options("AAPL")
    assert len(http.calls) == 3


# The method's lead on each refusal, before the argument named.
METHOD_LEAD = r"^find_tradable_options\(\): "


@pytest.mark.parametrize(
    ("arguments", "error", "message"),
    [
        (
            {"strike_price": 122.5},
            TypeError,
            METHOD_LEAD + r"strike_price .*not float; to pass this number",
        ),
        (
            {"strike_price": True},
            TypeError,
            METHOD_LEAD + r"strike_price must be a Decimal, a str or an int",
        ),
        ({"strike_price": "abc"}, ValueError, METHOD_LEAD + r"strike_price"),
        ({"option_type": "both"}, ValueError, METHOD_LEAD + r"option_type"),
        ({"expiration_date": "2026-1-2"}, ValueError, METHOD_LEAD + r"expiration_date"),
        (
            {"expiration_date": datetime.datetime(2026, 1, 2, 9, 30, tzinfo=datetime.UTC)},
            TypeError,
            METHOD_LEAD + r"expiration_date must be a datetime\.date or a str .*not datetime",
        ),
    ],
    ids=["float", "bool", "abc", "type", "date", "datetime"],
)
def test_a_refused_filter_raises_before_any_request(
    client: Client, http: HttpMock, arguments: dict[str, Any], error: type[Exception], message: str
):
    with pytest.raises(error, match=message):
        client.find_tradable_options("AAPL", **arguments)
    assert http.calls == []


def test_a_blank_symbol_raises_before_any_request(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=METHOD_LEAD + r"symbol"):
        client.find_tradable_options(" ")
    assert http.calls == []


def test_a_filter_passed_by_position_is_refused(client: Client, http: HttpMock):
    with pytest.raises(TypeError):
        client.find_tradable_options("AAPL", "2026-01-02")  # pyright: ignore[reportCallIssue] -- keyword-only
    assert http.calls == []


# Login guard


def test_the_lookups_run_without_a_login(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, query=SEARCH_QUERY, json=search_page())
    http.get(CHAIN_URL, json=chain())
    http.get(OPTION_INSTRUMENTS, query=CONTRACT_QUERY, json=option_page())
    http.get(OPTION_URL, json=option())

    found = logged_out_client.find_tradable_options("AAPL")
    logged_out_client.get_chains("AAPL")
    logged_out_client.get_option_instrument_data("AAPL", *CONTRACT)
    logged_out_client.get_option_instrument_data_by_id(OPTION_ID)

    assert [o.id for o in found] == [SEARCH_OPTION_ID]
    assert sent(http) == [
        INSTRUMENT_REQUEST,
        search_request(SEARCH_QUERY),
        INSTRUMENT_REQUEST,
        CHAIN_REQUEST,
        INSTRUMENT_REQUEST,
        search_request(CONTRACT_QUERY),
        ("GET", OPTION_URL, {}),
    ]
