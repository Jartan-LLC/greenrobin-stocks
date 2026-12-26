"""The order list and the open orders on both clients.

The account is read first, for its number; then every page is a signed GET to the v2 orders
path. The account number and the filters go on the first page only, and later pages follow
``next`` as given, which carries them (live, the next link carries ``account_number``,
``cursor`` and each filter). A failing page raises and returns nothing.
"""

import datetime
import re
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiOrder,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._crypto_trading_api.order_reads import OPEN_ORDERS_PAGE_SIZE
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_READ,
    ENDED_STATES,
    ON_ACCOUNT,
    ORDERS,
    ORDERS_URL,
    UNREADABLE_FIELDS,
    UNREADABLE_OPEN,
    assert_signed_request,
    keyed,
    methods_sent,
    on_account,
    order,
    page,
    serve_account,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

PAGE_2 = f"{on_account(ORDERS_URL)}&cursor=synthetic-c2"
PAGE_3 = f"{on_account(ORDERS_URL)}&cursor=synthetic-c3"
# The open orders' first page asks for pages of OPEN_ORDERS_PAGE_SIZE.
OPEN_FIRST = {**ON_ACCOUNT, "limit": str(OPEN_ORDERS_PAGE_SIZE)}


def ids(orders: list[CryptoApiOrder]) -> list[str | None]:
    return [o.id for o in orders]


# Every order from every page, flat, in Robinhood's order


def test_every_order_from_three_pages_in_order(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="o-1"), order(id="o-2")], PAGE_2))
    http.get(PAGE_2, json=page([order(id="o-3")], PAGE_3))
    http.get(PAGE_3, json=page([order(id="o-4", state="filled")]))

    orders = keyed(client).get_all_crypto_api_orders()

    assert ids(orders) == ["o-1", "o-2", "o-3", "o-4"]
    assert all(isinstance(o, CryptoApiOrder) for o in orders)
    assert methods_sent(http) == [
        ACCOUNT_READ,
        ("GET", on_account(ORDERS)),
        ("GET", f"{on_account(ORDERS)}&cursor=synthetic-c2"),
        ("GET", f"{on_account(ORDERS)}&cursor=synthetic-c3"),
    ]
    for call in http.calls:
        assert call.request.content == b""
        assert_signed_request(call.request, harness_run.clock.now())


def test_no_orders_give_an_empty_list(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([]))

    assert keyed(client).get_all_crypto_api_orders() == []


# A page that fails, has no results, or links off the host


def read_all(client: Client) -> object:
    return client.get_all_crypto_api_orders()


def read_open(client: Client) -> object:
    return client.get_all_open_crypto_api_orders()


# Each read, and the query of its first page.
READS = [
    pytest.param(read_all, ON_ACCOUNT, id="all"),
    pytest.param(read_open, OPEN_FIRST, id="open"),
]


@pytest.mark.parametrize(("read", "first"), READS)
def test_a_failing_later_page_raises_and_returns_nothing(
    client: Client, http: HttpMock, read: Callable[[Client], object], first: dict[str, str]
):
    serve_account(http)
    http.get(ORDERS_URL, query=first, json=page([order()], PAGE_2))
    http.get(PAGE_2, status=500, json={"type": "server_error", "errors": []})

    with pytest.raises(RequestRefusedError) as raised:
        read(keyed(client))

    assert raised.value.status == 500
    assert len(http.calls) == 3


@pytest.mark.parametrize(("read", "first"), READS)
@pytest.mark.parametrize("answer", [{"next": None}, {"results": "synthetic"}, ["synthetic"]])
def test_a_later_page_without_results_raises(
    client: Client,
    http: HttpMock,
    read: Callable[[Client], object],
    first: dict[str, str],
    answer: object,
):
    serve_account(http)
    http.get(ORDERS_URL, query=first, json=page([order()], PAGE_2))
    http.get(PAGE_2, json=answer)

    with pytest.raises(UnexpectedResponseError):
        read(keyed(client))

    assert len(http.calls) == 3


@pytest.mark.parametrize(("read", "first"), READS)
def test_a_next_link_off_the_host_is_never_sent(
    client: Client, http: HttpMock, read: Callable[[Client], object], first: dict[str, str]
):
    off_host = "https://elsewhere.example.com/api/v2/crypto/trading/orders/?cursor=c2"
    serve_account(http)
    http.get(ORDERS_URL, query=first, json=page([order()], off_host))

    with pytest.raises(UnexpectedResponseError):
        read(keyed(client))

    assert len(http.calls) == 2


# Each filter, sent only when given, on the first page only

# Each filter: the argument given, and the query parameter it sends.
FILTER_CASES: list[tuple[str, str, str, str]] = [
    ("created_at_start", "2026-11-01T00:00:00Z", "created_at_start", "2026-11-01T00:00:00Z"),
    ("created_at_end", "2026-11-18T23:59:59-05:00", "created_at_end", "2026-11-18T23:59:59-05:00"),
    ("updated_at_start", "2026-11-02T00:00:00Z", "updated_at_start", "2026-11-02T00:00:00Z"),
    ("updated_at_end", "2026-11-17T00:00:00Z", "updated_at_end", "2026-11-17T00:00:00Z"),
    ("symbol", " doge-usd ", "symbol", "DOGE-USD"),
    ("side", "sell", "side", "sell"),
    ("order_type", "stop_limit", "type", "stop_limit"),
    ("state", "partially_filled", "state", "partially_filled"),
]
FILTERS = [
    pytest.param({name: value}, {key: sent}, id=name) for name, value, key, sent in FILTER_CASES
]


@pytest.mark.parametrize(("given", "query"), FILTERS)
def test_each_filter_alone_is_sent_on_the_first_page_only(
    client: Client, http: HttpMock, given: dict[str, str], query: dict[str, str]
):
    serve_account(http)
    http.get(ORDERS_URL, query={**ON_ACCOUNT, **query}, json=page([order(id="o-1")], PAGE_2))
    http.get(PAGE_2, json=page([order(id="o-2")]))

    orders = keyed(client).get_all_crypto_api_orders(**given)  # pyright: ignore[reportArgumentType]

    assert ids(orders) == ["o-1", "o-2"]
    _, first, second = (call.request for call in http.calls)
    assert dict(first.url.params) == {**ON_ACCOUNT, **query}
    assert second.url.raw_path.decode() == f"{on_account(ORDERS)}&cursor=synthetic-c2"


def test_every_filter_together(client: Client, http: HttpMock):
    given = {name: value for name, value, _, _ in FILTER_CASES}
    query = {**ON_ACCOUNT, **{key: sent for _, _, key, sent in FILTER_CASES}}
    serve_account(http)
    http.get(ORDERS_URL, query=query, json=page([order()]))

    keyed(client).get_all_crypto_api_orders(**given)  # pyright: ignore[reportArgumentType]

    _, call = http.calls
    assert dict(call.request.url.params) == query
    # The account number goes first, then the filters in the signature's order.
    assert [key for key, _ in call.request.url.params.multi_items()] == list(query)


# A time bound: a datetime with a time zone, a date or a string

TIME_BOUNDS = ("created_at_start", "created_at_end", "updated_at_start", "updated_at_end")
EASTERN = datetime.timezone(datetime.timedelta(hours=-5))


@pytest.mark.parametrize("name", TIME_BOUNDS)
@pytest.mark.parametrize(
    ("value", "sent"),
    [
        pytest.param(
            datetime.datetime(2026, 11, 18, 23, 59, 59, tzinfo=EASTERN),
            "2026-11-19T04:59:59Z",
            id="aware-datetime-in-utc",
        ),
        pytest.param(
            datetime.datetime(2026, 11, 18, 9, 30, 0, 250000, tzinfo=EASTERN),
            "2026-11-18T14:30:00.250000Z",
            id="aware-datetime-with-microseconds",
        ),
        pytest.param(datetime.date(2026, 11, 18), "2026-11-18T00:00:00Z", id="date-midnight-utc"),
        pytest.param(" 2026-11-18T23:59:59-05:00 ", "2026-11-18T23:59:59-05:00", id="string"),
    ],
)
def test_a_time_bound_is_sent_as_utc_text_or_as_given(
    client: Client, http: HttpMock, name: str, value: object, sent: str
):
    serve_account(http)
    http.get(ORDERS_URL, query={**ON_ACCOUNT, name: sent}, json=page([order()]))

    keyed(client).get_all_crypto_api_orders(**{name: value})  # pyright: ignore[reportArgumentType]

    _, call = http.calls
    assert dict(call.request.url.params) == {**ON_ACCOUNT, name: sent}


@pytest.mark.parametrize("name", TIME_BOUNDS)
def test_a_naive_datetime_time_bound_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str
):
    naive = datetime.datetime(2026, 11, 18, 9, 30)  # noqa: DTZ001

    with pytest.raises(
        TypeError, match=f"^{name} must be a datetime with a time zone, not a naive"
    ):
        keyed(client).get_all_crypto_api_orders(**{name: naive})  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# A filter refused before anything is sent


@pytest.mark.parametrize(
    ("name", "types"),
    [
        *((name, "a datetime with a time zone, a datetime.date or a str") for name in TIME_BOUNDS),
        ("symbol", "a str or None"),
        ("side", "a str or None"),
        ("order_type", "a str or None"),
        ("state", "a str or None"),
    ],
)
def test_a_filter_of_another_type_raises_type_error_and_sends_nothing(
    client: Client, http: HttpMock, name: str, types: str
):
    with pytest.raises(TypeError, match=f"^{name} must be {types}, not int$"):
        keyed(client).get_all_crypto_api_orders(**{name: 5})  # pyright: ignore[reportArgumentType]

    assert http.calls == []


@pytest.mark.parametrize(
    ("given", "message"),
    [
        pytest.param(
            {"created_at_start": " "},
            "created_at_start must not be empty or blank",
            id="created_at_start",
        ),
        pytest.param(
            {"created_at_end": ""}, "created_at_end must not be empty or blank", id="created_at_end"
        ),
        pytest.param(
            {"updated_at_start": "  "},
            "updated_at_start must not be empty or blank",
            id="updated_at_start",
        ),
        pytest.param(
            {"updated_at_end": "\t"},
            "updated_at_end must not be empty or blank",
            id="updated_at_end",
        ),
        pytest.param({"symbol": "  "}, "symbol must not be empty or blank", id="symbol"),
        pytest.param({"side": "BUY"}, "side must be one of 'buy', 'sell', not 'BUY'", id="side"),
        pytest.param(
            {"order_type": "trailing_stop"},
            "order_type must be one of 'limit', 'market', 'stop_limit', 'stop_loss', not 'trailing_stop'",
            id="order_type",
        ),
        pytest.param(
            {"state": "pending"},
            "state must be one of 'open', 'canceled', 'partially_filled', 'filled', 'failed', not 'pending'",
            id="state",
        ),
    ],
)
def test_a_filter_value_refused_raises_value_error_and_sends_nothing(
    client: Client, http: HttpMock, given: dict[str, str], message: str
):
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        keyed(client).get_all_crypto_api_orders(**given)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# The open orders, over every page, unfiltered


def test_open_orders_are_every_state_but_the_ended_ones_from_every_page(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    first = [
        order(id=f"o-{state}", state=state) for state in ("open", "canceled", "partially_filled")
    ]
    second = [
        *(order(id=f"o-{state}", state=state) for state in ("filled", "failed")),
        order(id="o-pending", state="pending"),
        order(id="o-none", state=None),
        {k: v for k, v in order(id="o-absent").items() if k != "state"},
    ]
    serve_account(http)
    http.get(ORDERS_URL, query=OPEN_FIRST, json=page(first, PAGE_2))
    http.get(PAGE_2, json=page(second))

    open_orders = keyed(client).get_all_open_crypto_api_orders()

    assert ids(open_orders) == ["o-open", "o-partially_filled", "o-pending", "o-none", "o-absent"]
    assert methods_sent(http) == [
        ACCOUNT_READ,
        ("GET", f"{on_account(ORDERS)}&limit={OPEN_ORDERS_PAGE_SIZE}"),
        ("GET", f"{on_account(ORDERS)}&cursor=synthetic-c2"),
    ]
    for call in http.calls:
        assert_signed_request(call.request, harness_run.clock.now())


@pytest.mark.parametrize(
    "results",
    [
        pytest.param([], id="no-order"),
        pytest.param([order(state="filled"), order(state="canceled")], id="ended"),
    ],
)
def test_no_open_order_gives_an_empty_list(client: Client, http: HttpMock, results: list[Any]):
    serve_account(http)
    http.get(ORDERS_URL, query=OPEN_FIRST, json=page(results))

    assert keyed(client).get_all_open_crypto_api_orders() == []


# An order the model can't read: the open orders leave it out when ended and raise for it
# when open; the full list raises for it in any state


@pytest.mark.parametrize("unreadable", UNREADABLE_FIELDS)
@pytest.mark.parametrize("ended", ENDED_STATES)
def test_open_orders_leave_out_an_ended_order_the_model_cant_read(
    client: Client, http: HttpMock, ended: str, unreadable: dict[str, Any]
):
    first = [order(id="o-1"), order(id="o-ended", state=ended, **unreadable)]
    serve_account(http)
    http.get(ORDERS_URL, query=OPEN_FIRST, json=page(first, PAGE_2))
    http.get(PAGE_2, json=page([order(id="o-2", state="partially_filled")]))

    open_orders = keyed(client).get_all_open_crypto_api_orders()

    assert ids(open_orders) == ["o-1", "o-2"]


@pytest.mark.parametrize(("unreadable", "field"), UNREADABLE_OPEN)
def test_open_orders_raise_for_an_open_order_the_model_cant_read(
    client: Client, http: HttpMock, unreadable: object, field: str
):
    serve_account(http)
    http.get(ORDERS_URL, query=OPEN_FIRST, json=page([unreadable], PAGE_2))
    http.get(PAGE_2, json=page([order(id="o-2")]))

    with pytest.raises(UnreadableFieldError) as raised:
        keyed(client).get_all_open_crypto_api_orders()

    assert str(raised.value).startswith(f"{field}: expected")


@pytest.mark.parametrize("unreadable", UNREADABLE_FIELDS)
@pytest.mark.parametrize("ended", ENDED_STATES)
def test_every_order_raises_for_an_ended_order_the_model_cant_read(
    client: Client, http: HttpMock, ended: str, unreadable: dict[str, Any]
):
    (field,) = unreadable
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="o-1")], PAGE_2))
    http.get(PAGE_2, json=page([order(id="o-ended", state=ended, **unreadable)]))

    with pytest.raises(UnreadableFieldError) as raised:
        keyed(client).get_all_crypto_api_orders()

    assert str(raised.value).startswith(f"CryptoApiOrder.{field}: expected")
