"""Crypto order history, open orders and order details.

Every read is a ``CryptoOrder`` with exact numbers and timestamps, complete or raising: a
failed page raises, an empty history is ``[]``. An order id that would name another
resource is refused before anything is sent. The history and open-order reads read the
crypto account listing first; no read touches the pairs or a quote, except the test routine
``export_reads``, which reads the orders and then the pairs once.
"""

import re
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    CryptoCurrencyPair,
    CryptoOrder,
    CryptoOrderExecution,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto.history import read_orders
from greenrobin_stocks._crypto.reads import read_pairs
from greenrobin_stocks._models.base import build
from tests.conftest import NUMMUS, HttpMock
from tests.crypto.support import (
    ACCOUNTS_URL,
    DOGE_PAIR_ID,
    EXECUTION_ID,
    FEE_LISTS,
    FUNDING_SOURCE_ID,
    NOT_KNOWN_CLOSED,
    ORDER_ID_A,
    ORDER_ID_B,
    ORDER_ID_C,
    ORDERS_URL,
    PAIRS_URL,
    REFUSED_IDS,
    SYNTHETIC_FEES,
    UNREADABLE_ORDER_FIELDS,
    assert_not_logged_instead,
    assert_nothing_logged,
    fixture,
    history_order,
    next_link,
    on_client,
    open_order,
    order_execution,
    order_url,
    pair,
    pairs_page,
    recorded_order,
    register_crypto_account,
    register_pages,
    sent_requests,
    watch_logs,
)
from tests.declared_keys import assert_in_raw_only
from tests.harness import run_routine
from tests.support import REMOVED

pytestmark = pytest.mark.unit

# The crypto account listing, which every read here sends first.
LISTING = ("GET", ACCOUNTS_URL)


@pytest.fixture(autouse=True)
def one_crypto_account(http: HttpMock) -> None:
    """The login's one crypto account, in the listing every history read here reads first."""
    register_crypto_account(http)


BTC_PAIR_ID = "b7c00000-0000-4000-8000-000000000008"
ORDER_ID_D = "d0de0000-0000-4000-8000-00000000000d"

LIST_READS: list[Any] = [
    pytest.param(on_client(lambda c: c.get_all_crypto_orders()), id="get_all_crypto_orders"),
    pytest.param(
        on_client(lambda c: c.get_all_open_crypto_orders()), id="get_all_open_crypto_orders"
    ),
]


def register_history(http: HttpMock, *orders: dict[str, Any], per_page: int = 2) -> None:
    register_pages(http, ORDERS_URL, list(orders), per_page=per_page, query={})


# An order reads as a CryptoOrder, every digit and timestamp kept, .raw as sent


def test_an_order_reads_as_a_model_with_exact_values(client: Client, http: HttpMock):
    sent = open_order(ORDER_ID_A)
    register_history(http, sent)

    orders = client.get_all_crypto_orders()

    assert isinstance(orders, list)
    assert len(orders) == 1
    order = orders[0]
    assert type(order) is CryptoOrder
    assert order.raw == sent
    for name in (
        *("price", "quantity", "cumulative_quantity", "average_price", "canceled_quantity"),
        *("entered_price", "net_rounded_estimated_notional", "net_rounded_executed_notional"),
        *("rounded_estimated_notional_with_estimated_fee", "rounded_executed_notional"),
        *("rounded_executed_notional_with_fee", "total_executed_notional"),
    ):
        value = getattr(order, name)
        assert type(value) is Decimal
        assert value.as_tuple() == Decimal(sent[name]).as_tuple()
    assert order.canceled_at == datetime(2026, 2, 3, 4, 5, 30, tzinfo=UTC)
    assert (order.currency_code, order.derived_state, order.funding_source_id) == (
        "USD",
        "synthetic_derived_state",
        FUNDING_SOURCE_ID,
    )
    assert (order.initiator_type, order.placed_agent, order.state_group) == (
        "synthetic_initiator_type",
        "synthetic_placed_agent",
        "synthetic_state_group",
    )
    assert order.is_quantity_variable is False
    assert order.is_visible_to_user is True
    assert order.speculative is False
    (execution,) = order.executions or []
    assert type(execution) is CryptoOrderExecution
    assert execution.raw == sent["executions"][0]
    assert execution.id == EXECUTION_ID
    for name in ("effective_price", "fee_ratio", "notional", "quantity"):
        value = getattr(execution, name)
        assert type(value) is Decimal
        assert value.as_tuple() == Decimal(sent["executions"][0][name]).as_tuple()
    assert execution.timestamp == datetime(2026, 2, 3, 4, 6, 7, 654321, tzinfo=UTC)
    assert order.created_at == datetime.fromisoformat("2026-01-02T03:04:05.123456-05:00")
    assert order.updated_at == datetime(2026, 2, 3, 4, 5, 6, tzinfo=UTC)
    assert order.last_transaction_at == datetime(2026, 2, 3, 4, 6, 7, tzinfo=UTC)
    assert (order.id, order.state, order.cancel_url) == (
        ORDER_ID_A,
        "confirmed",
        f"{NUMMUS}/orders/{ORDER_ID_A}/cancel/",
    )
    assert (order.ref_id, order.account_id, order.currency_pair_id) == (
        sent["ref_id"],
        sent["account_id"],
        DOGE_PAIR_ID,
    )
    assert (order.side, order.type, order.time_in_force) == ("buy", "limit", "gtc")
    assert sent_requests(http) == [LISTING, ("GET", ORDERS_URL)]


# A fees list, as Robinhood sends it, reads: the list stays in .raw as received


@pytest.mark.parametrize("fees", FEE_LISTS)
@pytest.mark.parametrize("call", LIST_READS)
def test_a_list_read_returns_an_order_carrying_a_fees_list(
    client: Client, http: HttpMock, call: Callable[[Client], Any], fees: list[Any]
):
    register_history(http, open_order(ORDER_ID_A, fees=fees))

    (order,) = call(client)

    assert order.id == ORDER_ID_A
    assert order.raw["fees"] == fees


@pytest.mark.parametrize("fees", FEE_LISTS)
def test_an_order_s_details_carrying_a_fees_list_read(
    client: Client, http: HttpMock, fees: list[Any]
):
    http.get(order_url(ORDER_ID_A), json=open_order(ORDER_ID_A, fees=fees))

    order = client.get_crypto_order_info(ORDER_ID_A)

    assert order.id == ORDER_ID_A
    assert order.raw["fees"] == fees


def test_the_fees_list_is_the_received_object():
    sent = history_order(ORDER_ID_A, fees=SYNTHETIC_FEES)

    assert build(CryptoOrder, sent).raw["fees"] is sent["fees"]


def test_the_history_reads_an_order_with_every_recorded_key(client: Client, http: HttpMock):
    sent = recorded_order()
    register_history(http, sent)

    (order,) = client.get_all_crypto_orders()

    assert type(order) is CryptoOrder
    assert order.raw == sent


def test_the_details_read_an_order_with_every_recorded_key(client: Client, http: HttpMock):
    sent = recorded_order()
    http.get(order_url(ORDER_ID_A), json=sent)

    order = client.get_crypto_order_info(ORDER_ID_A)

    assert type(order) is CryptoOrder
    assert order.raw == sent


@pytest.mark.parametrize("name", ["entered_amount", "book_gain_loss"])
def test_a_held_set_key_stays_in_raw(name: str):
    sent = recorded_order()

    order = build(CryptoOrder, sent)

    assert_in_raw_only(CryptoOrder, order, {name: sent[name]})


def test_the_monetization_model_reads_as_text():
    order = build(CryptoOrder, recorded_order())

    assert order.monetization_model == "synthetic_monetization_model"


# An absent, null or empty field reads None, and nothing raises


@pytest.mark.parametrize(
    "field",
    [
        *("average_price", "cancel_url", "canceled_at", "entered_price", "state_group"),
        *("speculative", "executions", "monetization_model"),
    ],
)
@pytest.mark.parametrize("form", [REMOVED, None, ""], ids=["absent", "null", "empty"])
def test_an_absent_null_or_empty_field_reads_none(
    client: Client, http: HttpMock, field: str, form: Any
):
    register_history(http, open_order(ORDER_ID_A, **{field: form}))

    (order,) = client.get_all_crypto_orders()

    assert getattr(order, field) is None


# The whole history read raises on any record it can't read, closed or open, and no list


@pytest.mark.parametrize(("field", "value"), UNREADABLE_ORDER_FIELDS)
def test_an_unreadable_closed_order_fails_the_whole_history_read(
    client: Client, http: HttpMock, field: str, value: str
):
    register_history(http, history_order(ORDER_ID_A), history_order(ORDER_ID_B, **{field: value}))

    with pytest.raises(UnreadableFieldError, match=rf"^CryptoOrder\.{field}(: |\[)"):
        client.get_all_crypto_orders()


# The open-order read builds only the open orders: a closed one it can't read is skipped


@pytest.mark.parametrize(("field", "value"), UNREADABLE_ORDER_FIELDS)
def test_a_closed_order_a_field_can_t_read_doesn_t_stop_the_open_order_read(
    client: Client, http: HttpMock, field: str, value: str
):
    register_history(
        http,
        open_order(ORDER_ID_A),
        history_order(ORDER_ID_B, **{field: value}),
        open_order(ORDER_ID_C),
    )

    orders = client.get_all_open_crypto_orders()

    assert [order.id for order in orders] == [ORDER_ID_A, ORDER_ID_C]
    assert sent_requests(http) == [LISTING, ("GET", ORDERS_URL), ("GET", ORDERS_URL)]


@pytest.mark.parametrize(("field", "value"), UNREADABLE_ORDER_FIELDS)
def test_an_open_order_a_field_can_t_read_fails_the_open_order_read(
    client: Client, http: HttpMock, field: str, value: str
):
    register_history(http, history_order(ORDER_ID_A), open_order(ORDER_ID_B, **{field: value}))

    with pytest.raises(UnreadableFieldError, match=rf"^CryptoOrder\.{field}(: |\[)"):
        client.get_all_open_crypto_orders()


@pytest.mark.parametrize(("item", "message"), NOT_KNOWN_CLOSED)
def test_an_item_not_known_closed_fails_the_open_order_read(
    client: Client, http: HttpMock, item: Any, message: str
):
    register_history(http, history_order(ORDER_ID_A), item)

    with pytest.raises(UnreadableFieldError, match=message):
        client.get_all_open_crypto_orders()


# Two pages, in order, and only the two page GETs


def test_the_orders_of_both_pages_are_read_in_order(client: Client, http: HttpMock):
    register_history(
        http, history_order(ORDER_ID_A), history_order(ORDER_ID_B), history_order(ORDER_ID_C)
    )

    orders = client.get_all_crypto_orders()

    assert [order.id for order in orders] == [ORDER_ID_A, ORDER_ID_B, ORDER_ID_C]
    assert sent_requests(http) == [LISTING, ("GET", ORDERS_URL), ("GET", ORDERS_URL)]
    assert dict(http.calls[2].request.url.params) == {"cursor": "1"}


# A later page failing raises the request path's exception, never a partial list

PAGE_TWO_FAILURES: list[Any] = [
    pytest.param(({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError), id="500"),
    pytest.param(
        ({"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError), id="timeout"
    ),
    pytest.param(({"json": {"next": None}}, UnexpectedResponseError), id="no-results"),
]


@pytest.mark.parametrize("failure", PAGE_TWO_FAILURES)
@pytest.mark.parametrize("call", LIST_READS)
def test_a_failing_second_page_raises(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
    failure: tuple[dict[str, Any], type[Exception]],
):
    watch_logs(caplog)
    reply, error = failure
    http.get(
        ORDERS_URL,
        query={},
        json={
            "next": next_link(ORDERS_URL, {}, 1),
            "previous": None,
            "results": [open_order(ORDER_ID_A)],
        },
    )
    http.get(ORDERS_URL, query={"cursor": "1"}, **reply)

    with pytest.raises(error) as caught:
        call(client)

    if "status" in reply:
        assert isinstance(caught.value, RequestRefusedError)
        assert (caught.value.status, caught.value.body) == (500, {"detail": "synthetic"})
    assert sent_requests(http) == [LISTING, ("GET", ORDERS_URL), ("GET", ORDERS_URL)]
    assert_not_logged_instead(caplog)


# The committed empty history reads []


@pytest.mark.parametrize("call", LIST_READS)
def test_the_committed_empty_history_reads_empty(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    http.get(ORDERS_URL, query={}, json=fixture("get_all_crypto_orders"))

    assert call(client) == []
    assert sent_requests(http) == [LISTING, ("GET", ORDERS_URL)]


# Open orders are those with cancel_url set, whatever their state


def test_open_orders_are_those_with_a_cancel_url_whatever_their_state(
    client: Client, http: HttpMock
):
    register_history(
        http,
        open_order(ORDER_ID_A),
        history_order(ORDER_ID_B, state="confirmed", cancel_url=None),
        open_order(ORDER_ID_C, state="filled"),
    )

    orders = client.get_all_open_crypto_orders()

    assert [(order.id, order.state) for order in orders] == [
        (ORDER_ID_A, "confirmed"),
        (ORDER_ID_C, "filled"),
    ]
    assert all(type(order) is CryptoOrder for order in orders)
    assert sent_requests(http) == [LISTING, ("GET", ORDERS_URL), ("GET", ORDERS_URL)]


def test_no_order_with_a_cancel_url_gives_no_open_order(client: Client, http: HttpMock):
    register_history(
        http,
        history_order(ORDER_ID_A),
        history_order(ORDER_ID_B, state="cancelled", cancel_url=""),
        history_order(ORDER_ID_C, cancel_url=REMOVED),
    )

    assert client.get_all_open_crypto_orders() == []


# One order's details, from exactly one GET to its URL


def test_an_order_s_details_read_as_a_model(client: Client, http: HttpMock):
    sent = open_order(ORDER_ID_A)
    http.get(order_url(ORDER_ID_A), json=sent)

    order = client.get_crypto_order_info(ORDER_ID_A)

    assert type(order) is CryptoOrder
    assert order.raw == sent
    assert order.id == ORDER_ID_A
    assert order.average_price == Decimal("0.055555550000000000")
    assert order.last_transaction_at == datetime(2026, 2, 3, 4, 6, 7, tzinfo=UTC)
    assert sent_requests(http) == [("GET", order_url(ORDER_ID_A))]


# An unknown order raises with Robinhood's status and body, never None


def test_an_unknown_order_raises_with_status_and_body(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    watch_logs(caplog)
    body = {"detail": "Not found."}
    http.get(order_url(ORDER_ID_A), status=404, json=body)

    with pytest.raises(RequestRefusedError) as caught:
        client.get_crypto_order_info(ORDER_ID_A)

    error = caught.value
    assert (error.method, error.url, error.status, error.body) == (
        "GET",
        f"{NUMMUS}/orders/{{id}}/",
        404,
        body,
    )
    assert sent_requests(http) == [("GET", order_url(ORDER_ID_A))]
    assert_not_logged_instead(caplog)


# An order id that can't name an order is refused, nothing sent


def on_id(call: Callable[[Client, Any], object]) -> Callable[[Client, Any], object]:
    return call


ID_METHODS: list[Any] = [
    pytest.param(on_id(lambda c, i: c.get_crypto_order_info(i)), id="get_crypto_order_info"),
    pytest.param(on_id(lambda c, i: c.cancel_crypto_order(i)), id="cancel_crypto_order"),
]


@pytest.mark.parametrize("order_id", REFUSED_IDS)
@pytest.mark.parametrize("call", ID_METHODS)
def test_an_unusable_order_id_is_refused_before_any_request(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client, Any], object],
    order_id: str,
):
    watch_logs(caplog)

    shown = f"order_id must be one or more ASCII letters, digits or '-', not {order_id!r}"
    with pytest.raises(ValueError, match=f"^{re.escape(shown)}$"):
        call(client, order_id)

    assert http.calls == []
    assert_nothing_logged(caplog)


@pytest.mark.parametrize("order_id", [None, 7, b"a"])
@pytest.mark.parametrize("call", ID_METHODS)
def test_a_non_str_order_id_is_refused_before_any_request(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client, Any], object],
    order_id: object,
):
    watch_logs(caplog)

    with pytest.raises(
        TypeError, match=rf"^order_id must be a str, not {type(order_id).__name__}$"
    ):
        call(client, order_id)

    assert http.calls == []
    assert_nothing_logged(caplog)


def test_an_id_of_letters_digits_and_hyphens_is_sent_as_given(client: Client, http: HttpMock):
    http.get(f"{NUMMUS}/orders/Ab-09-z/", json=open_order(ORDER_ID_A))

    order = client.get_crypto_order_info("Ab-09-z")

    assert order.id == ORDER_ID_A
    assert [str(call.request.url) for call in http.calls] == [f"{NUMMUS}/orders/Ab-09-z/"]


def test_a_funding_source_or_execution_id_need_not_be_a_uuid(client: Client, http: HttpMock):
    register_history(
        http,
        open_order(
            ORDER_ID_A, funding_source_id="Ab-09-z", executions=[order_execution(id="Ab-09-z")]
        ),
    )

    (order,) = client.get_all_crypto_orders()

    assert order.funding_source_id == "Ab-09-z"
    assert [execution.id for execution in order.executions or []] == ["Ab-09-z"]


# Completed orders matched to their pairs, from the orders and pairs pages


def export_history(http: HttpMock) -> None:
    register_history(
        http,
        history_order(ORDER_ID_A, currency_pair_id=BTC_PAIR_ID, side="sell", type="market"),
        history_order(ORDER_ID_B, state="cancelled", currency_pair_id=DOGE_PAIR_ID),
        open_order(ORDER_ID_C, currency_pair_id=BTC_PAIR_ID),
        history_order(ORDER_ID_D, currency_pair_id=DOGE_PAIR_ID, fees=SYNTHETIC_FEES),
    )
    http.get(
        PAIRS_URL, query={}, json=pairs_page(pair("BTC", BTC_PAIR_ID), pair("DOGE", DOGE_PAIR_ID))
    )


def completed_with_pairs(
    orders: list[CryptoOrder], pairs: list[CryptoCurrencyPair]
) -> list[tuple[CryptoOrder, CryptoCurrencyPair]]:
    by_id = {p.id: p for p in pairs}
    return [
        (order, by_id[order.currency_pair_id])
        for order in orders
        if order.state == "filled" and order.cancel_url is None and order.currency_pair_id
    ]


def assert_export_rows(rows: list[tuple[CryptoOrder, CryptoCurrencyPair]]) -> None:
    assert [(order.id, p.symbol) for order, p in rows] == [
        (ORDER_ID_A, "BTC-USD"),
        (ORDER_ID_D, "DOGE-USD"),
    ]
    (first, first_pair), (second, second_pair) = rows
    assert first_pair.asset_currency is not None
    assert first_pair.asset_currency.code == "BTC"
    assert second_pair.asset_currency is not None
    assert second_pair.asset_currency.code == "DOGE"
    assert first.last_transaction_at == datetime(2026, 2, 3, 4, 6, 7, tzinfo=UTC)
    assert (first.type, first.side) == ("market", "sell")
    assert (first.raw["fees"], second.raw["fees"]) == ([], SYNTHETIC_FEES)
    assert first.quantity == Decimal(10)
    assert first.cumulative_quantity == Decimal(0)
    assert first.average_price == Decimal("0.05555555")


def test_completed_orders_resolve_their_pairs_from_one_pairs_read(client: Client, http: HttpMock):
    export_history(http)

    rows = completed_with_pairs(client.get_all_crypto_orders(), client.get_crypto_currency_pairs())

    assert_export_rows(rows)
    assert sent_requests(http) == [
        LISTING,
        ("GET", ORDERS_URL),
        ("GET", ORDERS_URL),
        ("GET", PAIRS_URL),
    ]


def export_reads(state: ClientState) -> Routine[tuple[list[CryptoOrder], list[CryptoCurrencyPair]]]:
    orders = yield from read_orders(state)
    pairs = yield from read_pairs(state)
    return orders, pairs


def test_the_orders_and_pairs_reads_compose_in_one_routine(client: Client, http: HttpMock):
    export_history(http)

    orders, pairs = run_routine(client, export_reads(client._state))

    assert_export_rows(completed_with_pairs(orders, pairs))
    assert sent_requests(http) == [
        LISTING,
        ("GET", ORDERS_URL),
        ("GET", ORDERS_URL),
        ("GET", PAIRS_URL),
    ]
