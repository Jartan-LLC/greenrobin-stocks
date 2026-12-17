"""The matching orders on both clients: keywords checked first, then one list read.

``symbol`` costs one instrument request, sent before the pages; every refusal sends nothing.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, cast

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    IncompleteResponseError,
    RequestFailedError,
    RequestRefusedError,
    StockOrder,
    StockOrderFilters,
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._stock_orders._history import matching
from greenrobin_stocks._stock_orders._history.matching import NONE_ONLY_FIELDS, find_orders
from tests.conftest import HttpMock
from tests.docstring_raises import raised
from tests.stock_orders.history.fixtures import (
    DEFAULT_QUERY,
    EMPTY_PAGE,
    GOOGL_ID,
    INSTRUMENTS_URL,
    LIST_REQUESTS,
    ORDERS_URL,
    PAGE_2_URL,
    RECORDED_ACCOUNT,
    UNREADABLE_FIELDS,
    all_orders,
    answer_listing,
    cancellable_order,
    first_order,
    first_page,
    googl_page,
    instrument_page_without_id,
    page,
    quantity_one_order,
    register_list,
    requests,
)

pytestmark = pytest.mark.unit


def ids(orders: list[dict[str, object]]) -> list[object]:
    return [order["id"] for order in orders]


def test_orders_are_matched_on_a_field_in_list_order(client: Client, http: HttpMock):
    answer_listing(http)
    register_list(http)

    found = client.find_stock_orders(state="filled")

    expected = [o for o in all_orders() if o["state"] == "filled"]
    assert [o.id for o in found] == ids(expected)
    assert len(found) == 13
    assert requests(http) == LIST_REQUESTS


def test_every_keyword_must_match(client: Client, http: HttpMock):
    answer_listing(http)
    register_list(http)

    found = client.find_stock_orders(state="filled", side="sell")

    expected = [o for o in all_orders() if o["state"] == "filled" and o["side"] == "sell"]
    assert [o.id for o in found] == ids(expected)
    assert 0 < len(found) < 13


def test_a_field_declared_from_the_live_reads_matches_as_a_keyword(client: Client, http: HttpMock):
    chosen, other = first_page()["results"][:2]
    chosen["placed_agent"], other["placed_agent"] = "synthetic-agent", "other-agent"
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(chosen, other))

    found = client.find_stock_orders(placed_agent="synthetic-agent")

    assert [o.id for o in found] == [chosen["id"]]


def test_a_none_value_matches_an_absent_field(client: Client, http: HttpMock):
    other = first_page()["results"][1]
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(cancellable_order(), other))

    found = client.find_stock_orders(cancel=None)

    assert [o.id for o in found] == [other["id"]]


def test_a_none_value_keeps_every_recorded_order(client: Client, http: HttpMock):
    answer_listing(http)
    register_list(http)

    assert len(client.find_stock_orders(cancel=None)) == 17


@pytest.mark.parametrize("quantity", [1, "1", Decimal("1.0")], ids=["int", "str", "decimal"])
def test_a_number_field_matches_as_a_number(
    client: Client, http: HttpMock, quantity: Decimal | str | int
):
    one = quantity_one_order()
    other = first_page()["results"][1]
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(other, one))

    found = client.find_stock_orders(quantity=quantity)

    assert [o.id for o in found] == [one["id"]]


@pytest.mark.parametrize("quantity", [1.0, True], ids=["float", "bool"])
def test_a_number_field_refuses_a_float_or_bool_before_sending(
    client: Client, http: HttpMock, quantity: object
):
    with pytest.raises(TypeError, match=r"^quantity must be a Decimal, a str or an int"):
        client.find_stock_orders(quantity=quantity)  # pyright: ignore[reportArgumentType] -- refused input

    assert http.calls == []


@pytest.mark.parametrize("keyword", ["order_form_version", "last_update_version"])
def test_a_whole_number_field_refuses_a_bool_before_sending(
    client: Client, http: HttpMock, keyword: str
):
    with pytest.raises(TypeError) as raised:
        client.find_stock_orders(**{keyword: True})  # pyright: ignore[reportArgumentType] -- refused input

    assert str(raised.value) == f"{keyword} must be an int or None, not bool"
    assert http.calls == []


def test_a_whole_number_field_matches_an_int(client: Client, http: HttpMock):
    chosen, other = first_page()["results"][:2]
    chosen["order_form_version"], other["order_form_version"] = 1, 2
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(chosen, other))

    found = client.find_stock_orders(order_form_version=1)

    assert [o.id for o in found] == [chosen["id"]]


@pytest.mark.parametrize(
    ("keyword", "value", "message"),
    [
        pytest.param(
            "created_at", "2024-01-01", "created_at must be a datetime or None, not str", id="date"
        ),
        pytest.param("state", 1, "state must be a str or None, not int", id="text"),
        pytest.param(
            "extended_hours", 0, "extended_hours must be a bool or None, not int", id="bool"
        ),
    ],
)
def test_a_value_of_another_type_than_its_field_is_refused_before_sending(
    client: Client, http: HttpMock, keyword: str, value: object, message: str
):
    with pytest.raises(TypeError) as raised:
        client.find_stock_orders(**{keyword: value})  # pyright: ignore[reportArgumentType] -- refused input

    assert str(raised.value) == message
    assert http.calls == []


# A list or a nested record matches only None


def none_only_values() -> dict[str, object]:
    """A non-``None`` value of each list- or model-typed field, as a recorded order holds it."""
    order = build(StockOrder, first_order())
    return {name: getattr(order, name) for name in NONE_ONLY_FIELDS}


def test_the_recorded_order_holds_a_value_for_each_none_only_field():
    assert {"executions", "executed_notional"} <= NONE_ONLY_FIELDS
    values = none_only_values()
    assert values["executions"]
    assert values["executed_notional"] is not None


@pytest.mark.parametrize(
    ("keyword", "value"),
    [
        pytest.param("executions", [1], id="executions-list"),
        pytest.param("executions", (), id="executions-tuple"),
        pytest.param("total_notional", object(), id="total_notional-object"),
    ],
)
def test_a_list_or_model_field_refuses_any_value_but_none_before_sending(
    client: Client, http: HttpMock, keyword: str, value: object
):
    with pytest.raises(TypeError) as raised_error:
        client.find_stock_orders(**{keyword: value})  # pyright: ignore[reportArgumentType] -- refused input

    assert str(raised_error.value) == f"{keyword} must be None, not {type(value).__name__}"
    assert http.calls == []


@pytest.mark.parametrize("keyword", sorted(NONE_ONLY_FIELDS))
def test_a_list_or_model_field_refuses_the_value_an_order_holds_before_sending(
    client: Client, http: HttpMock, keyword: str
):
    value = none_only_values()[keyword]
    if value is None:
        value = none_only_values()["executed_notional"]

    with pytest.raises(TypeError) as raised_error:
        client.find_stock_orders(**{keyword: value})  # pyright: ignore[reportArgumentType] -- refused input

    assert str(raised_error.value) == f"{keyword} must be None, not {type(value).__name__}"
    assert http.calls == []


def test_a_list_or_model_value_is_refused_before_the_symbol_is_read(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^executions must be None"):
        client.find_stock_orders(symbol="AAPL", executions=[1])  # pyright: ignore[reportArgumentType] -- refused input

    assert http.calls == []


@pytest.mark.parametrize("keyword", sorted(NONE_ONLY_FIELDS))
def test_none_still_matches_a_list_or_model_field_that_is_absent(
    client: Client, http: HttpMock, keyword: str
):
    held: dict[str, Any] = first_order()
    absent: dict[str, Any] = first_page()["results"][1]
    if held[keyword] is None:
        held[keyword] = held["executed_notional"]
    absent[keyword] = None
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(held, absent))

    found = client.find_stock_orders(**cast("StockOrderFilters", {keyword: None}))

    assert [o.id for o in found] == [absent["id"]]


def test_a_time_field_matches_an_aware_datetime_by_its_instant(client: Client, http: HttpMock):
    answer_listing(http)
    register_list(http)
    # The recorded orders were all created at 2026-01-02T03:04:05Z.
    same_instant = datetime(2026, 1, 1, 22, 4, 5, tzinfo=timezone(timedelta(hours=-5)))

    found = client.find_stock_orders(created_at=same_instant)

    assert [o.id for o in found] == ids(all_orders())


@pytest.mark.parametrize("keyword", ["created_at", "updated_at", "last_transaction_at"])
def test_a_time_field_refuses_a_naive_datetime_before_sending(
    client: Client, http: HttpMock, keyword: str
):
    naive = datetime(2026, 1, 2, 3, 4, 5)  # noqa: DTZ001 -- the naive value refused
    with pytest.raises(TypeError) as raised:
        client.find_stock_orders(**{keyword: naive})  # pyright: ignore[reportArgumentType] -- refused input

    assert str(raised.value) == (
        f"{keyword} must be a datetime with a time zone, not a naive datetime"
    )
    assert http.calls == []


@pytest.mark.parametrize("keyword", ["stat", "ftt_fees", "reject_reason"])
def test_a_keyword_that_isnt_a_field_is_refused_before_sending(
    client: Client, http: HttpMock, keyword: str
):
    with pytest.raises(ValueError, match="not a StockOrder field or symbol") as raised:
        client.find_stock_orders(**{keyword: "secret-value"})  # pyright: ignore[reportArgumentType] -- refused input

    assert repr(keyword) in str(raised.value)
    assert "secret-value" not in str(raised.value)
    assert http.calls == []


def test_every_unknown_keyword_is_named_in_the_order_given(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match="zeta") as raised:
        client.find_stock_orders(zeta=1, state="filled", alpha=2)  # pyright: ignore[reportCallIssue] -- refused input

    assert str(raised.value) == (
        "find_stock_orders can't match 'zeta', 'alpha': not a StockOrder field or symbol"
    )
    assert http.calls == []


def test_a_symbol_is_resolved_with_one_instrument_request_before_the_pages(
    client: Client, http: HttpMock
):
    http.get(INSTRUMENTS_URL, query={"symbol": "GOOGL"}, json=googl_page())
    answer_listing(http)
    register_list(http)

    found = client.find_stock_orders(symbol="googl")

    expected = [o for o in all_orders() if o["instrument_id"] == GOOGL_ID]
    assert [o.id for o in found] == ids(expected)
    assert len(found) == 2
    assert requests(http) == [("GET", INSTRUMENTS_URL, {"symbol": "GOOGL"}), *LIST_REQUESTS]


def test_a_symbol_matches_its_instrument_id_in_any_case(client: Client, http: HttpMock):
    upper = first_order()
    upper["instrument_id"] = GOOGL_ID.upper()
    other = first_page()["results"][1]
    other["instrument_id"] = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
    http.get(INSTRUMENTS_URL, query={"symbol": "GOOGL"}, json=googl_page())
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(upper, other))

    found = client.find_stock_orders(symbol="GOOGL")

    assert [o.id for o in found] == [upper["id"]]


def test_an_unknown_symbol_raises_after_one_request(client: Client, http: HttpMock):
    http.get(INSTRUMENTS_URL, query={"symbol": "ZZZZ"}, json=EMPTY_PAGE)

    with pytest.raises(UnknownSymbolError) as raised:
        client.find_stock_orders(symbol="ZZZZ")

    assert raised.value.symbol == "ZZZZ"
    assert "'ZZZZ'" in str(raised.value)
    assert requests(http) == [("GET", INSTRUMENTS_URL, {"symbol": "ZZZZ"})]


@pytest.mark.parametrize("symbol", ["aapl", " aapl"], ids=["lower", "padded"])
def test_an_instrument_without_an_id_raises_naming_the_symbol_sent(
    client: Client, http: HttpMock, symbol: str
):
    http.get(INSTRUMENTS_URL, query={"symbol": "AAPL"}, json=instrument_page_without_id())

    with pytest.raises(IncompleteResponseError) as raised_error:
        client.find_stock_orders(symbol=symbol)

    assert (raised_error.value.field, raised_error.value.subject) == ("id", "AAPL")
    assert requests(http) == [("GET", INSTRUMENTS_URL, {"symbol": "AAPL"})]


def test_matching_resolves_the_symbol_with_the_shared_id_lookup():
    assert matching.instrument_id_for_symbol.__module__ == (
        "greenrobin_stocks._market_data._lookups.instruments"
    )
    assert not hasattr(matching, "instrument_for_symbol")


def test_find_orders_raises_section_names_each_error_it_raises():
    assert raised(find_orders) == {
        ValueError,
        TypeError,
        UnknownSymbolError,
        IncompleteResponseError,
        DefaultAccountError,
        RequestFailedError,
        UnexpectedResponseError,
        UnreadableFieldError,
    }


def test_no_match_reads_as_no_orders(client: Client, http: HttpMock):
    answer_listing(http)
    register_list(http)

    assert client.find_stock_orders(state="filled", side="short") == []


def test_no_keyword_reads_every_order(client: Client, http: HttpMock):
    answer_listing(http)
    register_list(http)
    every = client.get_all_stock_orders()
    http.reset()
    answer_listing(http)
    register_list(http)

    found = client.find_stock_orders()

    assert [o.raw for o in found] == [o.raw for o in every]
    assert requests(http) == LIST_REQUESTS


def test_a_failed_page_raises(client: Client, http: HttpMock):
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=first_page())
    http.get(PAGE_2_URL, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.find_stock_orders(state="filled")

    assert raised.value.status == 500


@pytest.mark.parametrize(("field", "value"), UNREADABLE_FIELDS)
def test_an_order_the_model_cant_read_raises_with_no_partial_list(
    client: Client, http: HttpMock, field: str, value: object
):
    closed = first_page()["results"][1]
    closed[field] = value
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(first_order(), closed))

    with pytest.raises(UnreadableFieldError) as raised:
        client.find_stock_orders(state="filled")

    assert str(raised.value).startswith(f"StockOrder.{field}:")


def test_a_ref_id_that_isnt_a_uuid_matches_as_text(client: Client, http: HttpMock):
    order = first_order()
    order["ref_id"] = "synthetic-ref"
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(first_page()["results"][1], order))

    found = client.find_stock_orders(ref_id="synthetic-ref")

    assert [o.raw for o in found] == [order]


# Only one account's orders


def test_an_account_number_is_sent_as_the_account_filter(client: Client, http: HttpMock):
    answer_listing(http)
    register_list(http)

    found = client.find_stock_orders(account_number=RECORDED_ACCOUNT, state="filled")

    assert len(found) == 13
    assert requests(http) == LIST_REQUESTS


def test_an_account_number_and_a_symbol_send_the_instrument_read_then_the_filtered_list(
    client: Client, http: HttpMock
):
    http.get(INSTRUMENTS_URL, query={"symbol": "GOOGL"}, json=googl_page())
    answer_listing(http)
    register_list(http)

    found = client.find_stock_orders(symbol="GOOGL", account_number=RECORDED_ACCOUNT)

    assert len(found) == 2
    assert requests(http) == [("GET", INSTRUMENTS_URL, {"symbol": "GOOGL"}), *LIST_REQUESTS]


@pytest.mark.parametrize(
    ("account_number", "error"),
    [
        pytest.param("", ValueError, id="empty"),
        pytest.param("Ä1234567", ValueError, id="non-ascii"),
        pytest.param(12345678, TypeError, id="non-str"),
    ],
)
def test_a_bad_account_number_is_refused_before_the_symbol_is_read(
    client: Client, http: HttpMock, account_number: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be"):
        client.find_stock_orders(account_number=account_number, symbol="AAPL")  # pyright: ignore[reportArgumentType] -- refused input

    assert http.calls == []


# The check order: names first, then numbers, then the symbol


def test_an_unknown_keyword_is_refused_before_a_float_value(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match="'stat'"):
        client.find_stock_orders(stat="x", quantity=1.0)  # pyright: ignore[reportCallIssue, reportArgumentType] -- refused input

    assert http.calls == []


def test_a_float_value_is_refused_before_the_symbol_is_read(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^quantity "):
        client.find_stock_orders(symbol="ZZZZ", quantity=1.0)  # pyright: ignore[reportArgumentType] -- refused input

    assert http.calls == []
