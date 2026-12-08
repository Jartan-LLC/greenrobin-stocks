"""Positions as models, every account or one; and ``read_open_positions`` for holdings.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent; ``read_open_positions`` runs through each client's ``_run``, so both drivers
run it.
"""

import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    RequestRefusedError,
    StockPosition,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts._records import read_open_positions
from tests.accounts.records.support import (
    FIRST,
    POSITIONS,
    SECOND,
    answer_pages,
    edited,
    get,
    open_positions,
    page_link,
    positions,
    sent,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

UPDATED = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
OPEN = {"nonzero": "true"}
NO_QUERY: dict[str, str] = {}
SHARES_FIELDS = (
    "shares_available_for_exercise",
    "shares_available_for_sells",
    "shares_held_for_buys",
    "shares_held_for_sells",
    "shares_held_for_stock_grants",
    "shares_held_for_options_collateral",
    "shares_held_for_options_events",
    "shares_held_for_asset_transfer",
    "shares_pending_from_options_events",
    "shares_available_for_closing_short_position",
)
REFUSED = [
    pytest.param("", ValueError, id="empty"),
    pytest.param("../orders", ValueError, id="path"),
    pytest.param("AB 12", ValueError, id="space"),
    pytest.param(12345, TypeError, id="int"),
]
# (method, the query every page request carries besides the number)
READS = [
    pytest.param(("get_all_positions", NO_QUERY), id="all"),
    pytest.param(("get_open_stock_positions", OPEN), id="open"),
]
Read = tuple[str, dict[str, str]]


def ids(result: list[StockPosition]) -> list[str | None]:
    return [position.instrument_id for position in result]


def test_all_positions_read_every_position_with_no_query(client: Client, http: HttpMock):
    entries = positions()
    answer_pages(http, POSITIONS, positions())

    result = client.get_all_positions()

    assert all(isinstance(position, StockPosition) for position in result)
    assert ids(result) == [entry["instrument_id"] for entry in entries]
    assert [position.quantity for position in result] == [
        Decimal(0),
        Decimal("1.55555555"),
        Decimal(0),
    ]
    assert sent(http) == [get(POSITIONS)]


def test_open_positions_send_nonzero_only(client: Client, http: HttpMock):
    answer_pages(http, POSITIONS, open_positions(), **OPEN)

    result = client.get_open_stock_positions()

    assert len(result) == 1
    assert result[0].quantity == Decimal("1.55555555")
    assert sent(http) == [get(POSITIONS, **OPEN)]


@pytest.mark.parametrize("read", READS)
def test_a_given_number_goes_on_every_page_request_with_no_listing(
    client: Client, http: HttpMock, read: Read
):
    method, query = read
    first, second, third = positions()
    answer_pages(http, POSITIONS, [first], [second, third], **query, account_number=SECOND)

    result = getattr(client, method)(account_number=SECOND)

    assert ids(result) == [entry["instrument_id"] for entry in (first, second, third)]
    assert sent(http) == [
        get(POSITIONS, **query, account_number=SECOND),
        get(POSITIONS, cursor="page2"),
    ]


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(("value", "error"), REFUSED)
def test_a_refused_number_raises_and_sends_nothing(
    client: Client,
    http: HttpMock,
    read: Read,
    value: Any,
    error: type[Exception],
):
    method, _ = read

    with pytest.raises(error, match=r"^account_number must be "):
        getattr(client, method)(account_number=value)

    assert http.calls == []


def test_the_non_zero_position_reads_its_kinds(client: Client, http: HttpMock):
    entry = positions()[1]
    answer_pages(http, POSITIONS, positions())

    position = client.get_all_positions()[1]

    assert position.quantity == Decimal("1.55555555")
    for name in (
        "average_buy_price",
        "pending_average_buy_price",
        "intraday_average_buy_price",
        "intraday_quantity",
        *SHARES_FIELDS,
        "clearing_cost_basis",
    ):
        value = getattr(position, name)
        assert isinstance(value, Decimal), name
        assert value == Decimal(entry[name]), name
    assert position.instrument_id == "beefcafe-0000-4000-8000-000000000003"
    for name in ("instrument", "account", "url", "symbol", "account_number", "type"):
        assert getattr(position, name) == entry[name], name
    assert position.account_number == FIRST
    assert position.type == "long"
    assert position.has_selectable_lots is False
    assert position.custom_tax_lot_selection_eligible is True
    assert position.is_primary_account is True
    assert position.created_at == UPDATED
    assert position.updated_at == UPDATED
    assert position.clearing_average_cost == Decimal("0.64")
    assert position.clearing_intraday_realized_gain_loss is None
    assert position.avg_cost_affected_reason is None
    assert position.raw == entry


@pytest.mark.parametrize(
    "reason",
    [
        pytest.param(["made-up reason"], id="one"),
        pytest.param(["made-up reason", "another made-up reason"], id="two"),
        pytest.param([], id="empty"),
        pytest.param(None, id="null"),
    ],
)
def test_the_average_cost_reason_reads_as_the_list_sent(
    client: Client, http: HttpMock, reason: list[str] | None
):
    answer_pages(
        http, POSITIONS, [edited(open_positions()[0], avg_cost_affected_reason=reason)], **OPEN
    )

    result = client.get_open_stock_positions()

    assert [position.avg_cost_affected_reason for position in result] == [reason]


def test_a_page_with_one_listed_reason_returns_every_position(client: Client, http: HttpMock):
    first, second, third = positions()
    edited(second, avg_cost_affected=True, avg_cost_affected_reason=["made-up reason"])
    answer_pages(http, POSITIONS, [first, second, third], **OPEN)

    result = client.get_open_stock_positions()

    assert ids(result) == [entry["instrument_id"] for entry in (first, second, third)]
    assert [position.avg_cost_affected_reason for position in result] == [
        None,
        ["made-up reason"],
        None,
    ]


@pytest.mark.parametrize(
    "reason",
    [
        pytest.param("made-up reason", id="string"),
        pytest.param(1, id="number"),
        pytest.param(True, id="boolean"),
        pytest.param({"reason": "made-up reason"}, id="object"),
        pytest.param(["made-up reason", 1], id="number-item"),
        pytest.param([None], id="null-item"),
    ],
)
def test_an_average_cost_reason_not_a_list_of_strings_raises(
    client: Client, http: HttpMock, reason: object
):
    answer_pages(
        http, POSITIONS, [edited(open_positions()[0], avg_cost_affected_reason=reason)], **OPEN
    )

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_open_stock_positions()

    assert str(raised.value) == (
        "StockPosition.avg_cost_affected_reason: expected a value _reasons accepts"
    )


@pytest.mark.parametrize("read", READS)
def test_two_pages_give_both_pages_positions_in_order(client: Client, http: HttpMock, read: Read):
    method, query = read
    first, second, third = positions()
    answer_pages(http, POSITIONS, [first, second], [third], **query)

    result = getattr(client, method)()

    assert ids(result) == [entry["instrument_id"] for entry in (first, second, third)]
    assert sent(http) == [get(POSITIONS, **query), get(POSITIONS, cursor="page2")]


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(
    ("second_page", "error"),
    [
        pytest.param({"status": 500, "json": {}}, RequestRefusedError, id="failed"),
        pytest.param({"json": {"next": None}}, UnexpectedResponseError, id="no-results"),
    ],
)
def test_a_bad_second_page_raises_with_no_partial_list(
    client: Client,
    http: HttpMock,
    read: Read,
    second_page: dict[str, Any],
    error: type[Exception],
):
    method, query = read
    http.get(POSITIONS, query=query, json={"next": page_link(POSITIONS), "results": positions()})
    http.get(page_link(POSITIONS), **second_page)

    with pytest.raises(error):
        getattr(client, method)()

    assert len(http.calls) == 2


@pytest.mark.parametrize("read", READS)
def test_an_empty_results_gives_an_empty_list(client: Client, http: HttpMock, read: Read):
    method, query = read
    answer_pages(http, POSITIONS, [], **query)

    assert getattr(client, method)() == []


# read_open_positions, the holdings routine, on both drivers


def test_read_open_positions_reads_every_account_with_nonzero(client: Client, http: HttpMock):
    answer_pages(http, POSITIONS, open_positions(), **OPEN)

    result = client._run(read_open_positions(client._state))

    assert [position.quantity for position in result] == [Decimal("1.55555555")]
    assert sent(http) == [get(POSITIONS, **OPEN)]


def test_read_open_positions_reads_one_account_every_page(client: Client, http: HttpMock):
    first, second, _ = positions()
    answer_pages(http, POSITIONS, [first], [second], **OPEN, account_number=FIRST)

    result = client._run(read_open_positions(client._state, FIRST))

    assert ids(result) == [first["instrument_id"], second["instrument_id"]]
    assert sent(http) == [
        get(POSITIONS, **OPEN, account_number=FIRST),
        get(POSITIONS, cursor="page2"),
    ]


def test_read_open_positions_raises_on_a_failed_page_with_no_list(client: Client, http: HttpMock):
    http.get(
        POSITIONS, query=OPEN, json={"next": page_link(POSITIONS), "results": open_positions()}
    )
    http.get(page_link(POSITIONS), status=500, json={})

    with pytest.raises(RequestRefusedError):
        client._run(read_open_positions(client._state))


@pytest.mark.parametrize(("value", "error"), REFUSED)
def test_read_open_positions_refuses_a_bad_number_before_any_request(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be "):
        client._run(read_open_positions(client._state, value))

    assert http.calls == []
