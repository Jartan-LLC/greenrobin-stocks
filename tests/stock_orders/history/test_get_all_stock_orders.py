"""The order history on both clients: every page as ``StockOrder`` models, or raising.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent.
"""

import datetime
from decimal import Decimal

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    RequestRefusedError,
    RequestTimeoutError,
    StockOrder,
    StockOrderExecution,
    StockOrderNotional,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.stock_orders.history.fixtures import (
    DEFAULT_QUERY,
    EMPTY_PAGE,
    LIST_REQUESTS,
    LISTING_REQUEST,
    ORDERS_URL,
    PAGE_2_URL,
    RECORDED_ACCOUNT,
    UNREADABLE_FIELDS,
    all_orders,
    answer_listing,
    first_order,
    first_page,
    page,
    partly_filled_cancelled_order,
    register_list,
    requests,
    unfilled_cancelled_order,
    unreadable_order,
)

pytestmark = pytest.mark.unit

ID_FIELDS = ("id", "instrument_id")
TEXT_FIELDS = (
    "ref_id",
    "url",
    "account",
    "instrument",
    "position",
    "state",
    "derived_state",
    "side",
    "type",
    "time_in_force",
    "trigger",
    "market_hours",
    "position_effect",
)
NUMBER_FIELDS = (
    "quantity",
    "cumulative_quantity",
    "average_price",
    "fees",
    "sec_fees",
    "taf_fees",
    "cat_fees",
)
TIMESTAMP_FIELDS = ("created_at", "updated_at", "last_transaction_at")


def test_the_first_order_reads_as_a_model_with_its_fields_kinds(client: Client, http: HttpMock):
    payload = first_order()
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(first_order()))

    orders = client.get_all_stock_orders()

    assert type(orders) is list
    assert len(orders) == 1
    order = orders[0]
    assert isinstance(order, StockOrder)
    for name in ID_FIELDS + TEXT_FIELDS:
        assert getattr(order, name) == payload[name], name
    assert order.extended_hours is payload["extended_hours"]
    for name in NUMBER_FIELDS:
        assert getattr(order, name) == Decimal(payload[name]), name
        assert str(getattr(order, name)) == payload[name], name
    for name in TIMESTAMP_FIELDS:
        value = getattr(order, name)
        assert isinstance(value, datetime.datetime), name
        assert value.tzinfo is not None, name
    assert order.quantity == Decimal("0.05555555")
    assert order.average_price == Decimal("137.01711110")
    assert str(order.sec_fees) == "0.00"
    assert (order.price, order.stop_price, order.cancel, order.reject_reason) == (
        None,
        None,
        None,
        None,
    )


def test_the_orders_fills_and_notionals_read_as_nested_models(client: Client, http: HttpMock):
    payload = first_order()
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(first_order()))

    (order,) = client.get_all_stock_orders()

    assert order.executions is not None
    (execution,) = order.executions
    sent = payload["executions"][0]
    assert isinstance(execution, StockOrderExecution)
    assert execution.id == sent["id"]
    for name in ("price", "quantity", "rounded_notional", "fees"):
        assert getattr(execution, name) == Decimal(sent[name]), name
    assert type(execution.settlement_date) is datetime.date
    assert isinstance(execution.timestamp, datetime.datetime)
    assert execution.timestamp.tzinfo is not None
    notional = order.executed_notional
    assert isinstance(notional, StockOrderNotional)
    assert notional.amount == Decimal("14.03")
    assert notional.currency_code == payload["executed_notional"]["currency_code"]
    assert notional.currency_id == payload["executed_notional"]["currency_id"]
    assert order.dollar_based_amount is None
    if payload["total_notional"] is None:
        assert order.total_notional is None
    else:
        assert isinstance(order.total_notional, StockOrderNotional)
        assert order.total_notional.amount == Decimal(payload["total_notional"]["amount"])


def test_every_record_keeps_its_payload_and_undeclared_keys_stay_in_raw(
    client: Client, http: HttpMock
):
    payload = first_order()
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(first_order()))

    (order,) = client.get_all_stock_orders()

    assert order.raw == payload
    assert order.executions is not None
    assert order.executions[0].raw == payload["executions"][0]
    assert order.executed_notional is not None
    assert order.executed_notional.raw == payload["executed_notional"]
    assert order.order_form_type == payload["order_form_type"]
    assert order.raw["ftt_fees"] == payload["ftt_fees"]
    with pytest.raises(AttributeError):
        getattr(order, "ftt_fees")  # noqa: B009 -- the attribute must not exist


def test_both_pages_are_read_in_order_with_only_the_two_page_requests(
    client: Client, http: HttpMock
):
    answer_listing(http)
    register_list(http)

    orders = client.get_all_stock_orders()

    assert [order.id for order in orders] == [o["id"] for o in all_orders()]
    assert len(orders) == 17
    assert requests(http) == LIST_REQUESTS


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        pytest.param(
            {"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError, id="500"
        ),
        pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
    ],
)
def test_a_failed_second_page_raises_with_no_partial_list(
    client: Client, http: HttpMock, reply: dict[str, object], error: type[Exception]
):
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=first_page())
    http.get(PAGE_2_URL, **reply)

    with pytest.raises(error) as raised:
        client.get_all_stock_orders()

    if isinstance(raised.value, RequestRefusedError):
        assert raised.value.status == 500
        assert raised.value.body == {"detail": "synthetic"}
    assert requests(http) == LIST_REQUESTS


def test_an_empty_list_reads_as_no_orders(client: Client, http: HttpMock):
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=EMPTY_PAGE)

    assert client.get_all_stock_orders() == []


def test_an_unreadable_field_raises_naming_the_model_and_field(client: Client, http: HttpMock):
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(unreadable_order()))

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_all_stock_orders()

    assert str(raised.value).startswith("StockOrder.average_price:")
    assert "not-a-number" not in str(raised.value)


@pytest.mark.parametrize(("field", "value"), UNREADABLE_FIELDS)
def test_a_closed_order_the_model_cant_read_raises_with_no_partial_list(
    client: Client, http: HttpMock, field: str, value: object
):
    # Unlike the open-order reads, the history reads every order, so it doesn't skip one.
    closed = unfilled_cancelled_order()
    closed[field] = value
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(first_order(), closed))

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_all_stock_orders()

    assert str(raised.value).startswith(f"StockOrder.{field}:")


def test_a_ref_id_that_isnt_a_uuid_reads_as_the_text_sent(client: Client, http: HttpMock):
    order = first_order()
    order["ref_id"] = "synthetic-ref"
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(order))

    (found,) = client.get_all_stock_orders()

    assert found.ref_id == "synthetic-ref"


DATED_QUERY = {**DEFAULT_QUERY, "updated_at[gte]": "2026-01-02"}


@pytest.mark.parametrize(
    ("arguments", "query"),
    [
        pytest.param({}, DEFAULT_QUERY, id="no-filter"),
        pytest.param({"account_number": RECORDED_ACCOUNT}, DEFAULT_QUERY, id="account"),
        pytest.param({"start_date": "2026-01-02"}, DATED_QUERY, id="start-date"),
        pytest.param(
            {"account_number": RECORDED_ACCOUNT, "start_date": "2026-01-02"},
            DATED_QUERY,
            id="both",
        ),
    ],
)
def test_the_filters_are_sent_as_given_and_nothing_else(
    client: Client, http: HttpMock, arguments: dict[str, str], query: dict[str, str]
):
    answer_listing(http)
    register_list(http, query)

    orders = client.get_all_stock_orders(**arguments)

    assert len(orders) == 17
    assert requests(http)[:2] == [LISTING_REQUEST, ("GET", ORDERS_URL, query)]
    assert requests(http)[2:] == LIST_REQUESTS[2:]


BAD_ACCOUNT_NUMBERS = [
    pytest.param("", ValueError, id="empty"),
    pytest.param("\u00c41234567", ValueError, id="non-ascii"),
    pytest.param(12345678, TypeError, id="non-str"),
]


@pytest.mark.parametrize(("account_number", "error"), BAD_ACCOUNT_NUMBERS)
def test_a_bad_account_number_is_refused_before_any_request(
    client: Client, http: HttpMock, account_number: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be"):
        client.get_all_stock_orders(account_number=account_number)  # pyright: ignore[reportArgumentType] -- refused input

    assert requests(http) == []


EASTERN = datetime.timezone(datetime.timedelta(hours=-5))


@pytest.mark.parametrize(
    ("start_date", "sent"),
    [
        pytest.param(
            datetime.datetime(2026, 1, 2, 9, 30, tzinfo=EASTERN),
            "2026-01-02T14:30:00Z",
            id="aware-datetime-in-utc",
        ),
        pytest.param(
            datetime.datetime(2026, 1, 2, 14, 30, 0, 250000, tzinfo=datetime.UTC),
            "2026-01-02T14:30:00.250000Z",
            id="microseconds",
        ),
        pytest.param(datetime.date(2026, 1, 2), "2026-01-02T00:00:00Z", id="date-midnight-utc"),
        pytest.param("2026-01-02T09:30:00-05:00", "2026-01-02T09:30:00-05:00", id="str-as-given"),
        pytest.param(" 2026-01-02\n", "2026-01-02", id="str-stripped"),
    ],
)
def test_the_start_date_is_sent_as_a_utc_instant_or_the_str_given(
    client: Client, http: HttpMock, start_date: str | datetime.date, sent: str
):
    answer_listing(http)
    register_list(http, {**DEFAULT_QUERY, "updated_at[gte]": sent})

    orders = client.get_all_stock_orders(start_date=start_date)

    assert len(orders) == 17
    assert requests(http)[1] == ("GET", ORDERS_URL, {**DEFAULT_QUERY, "updated_at[gte]": sent})
    assert requests(http)[2:] == LIST_REQUESTS[2:]


@pytest.mark.parametrize(
    ("start_date", "error", "message"),
    [
        pytest.param(
            datetime.datetime(2026, 1, 2, 9, 30),  # noqa: DTZ001 -- the naive value refused
            TypeError,
            "start_date must be a datetime with a time zone, not a naive datetime; ",
            id="naive-datetime",
        ),
        pytest.param("", ValueError, "start_date must not be empty or blank", id="empty"),
        pytest.param(" \t", ValueError, "start_date must not be empty or blank", id="blank"),
        pytest.param(
            20260102,
            TypeError,
            "start_date must be a datetime with a time zone, a datetime.date or a str, not int",
            id="non-str",
        ),
    ],
)
def test_a_start_date_that_names_no_instant_is_refused_before_any_request(
    client: Client, http: HttpMock, start_date: object, error: type[Exception], message: str
):
    with pytest.raises(error) as raised:
        client.get_all_stock_orders(start_date=start_date)  # pyright: ignore[reportArgumentType] -- refused input

    assert str(raised.value).startswith(message)
    assert requests(http) == []


def test_completed_orders_give_what_the_export_needs_with_no_further_request(
    client: Client, http: HttpMock
):
    filled, partly, unfilled = (
        first_order(),
        partly_filled_cancelled_order(),
        unfilled_cancelled_order(),
    )
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=page(filled, partly, unfilled))

    orders = client.get_all_stock_orders()
    kept = [o for o in orders if o.state == "filled" or (o.cumulative_quantity or 0) > 0]

    assert [o.id for o in kept] == [filled["id"], partly["id"]]
    assert [o.state for o in orders] == ["filled", "cancelled", "cancelled"]
    for order, payload in zip(kept, (filled, partly), strict=True):
        assert order.side == payload["side"]
        assert order.quantity == Decimal(payload["quantity"])
        assert order.cumulative_quantity == Decimal(payload["cumulative_quantity"])
        assert order.average_price == (
            None if payload["average_price"] is None else Decimal(payload["average_price"])
        )
        assert order.instrument_id == payload["instrument_id"]
        assert order.instrument == payload["instrument"]
        assert order.account == payload["account"]
        assert order.fees == Decimal(payload["fees"])
        assert order.cancel is None
        assert order.type == payload["type"]
        assert isinstance(order.last_transaction_at, datetime.datetime)
        assert order.executions is not None
        (execution,) = order.executions
        sent = payload["executions"][0]
        assert isinstance(execution.timestamp, datetime.datetime)
        assert execution.quantity == Decimal(sent["quantity"])
        assert execution.price == Decimal(sent["price"])
    assert requests(http) == [LISTING_REQUEST, ("GET", ORDERS_URL, DEFAULT_QUERY)]
