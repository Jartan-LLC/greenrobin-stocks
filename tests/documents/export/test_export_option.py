"""The option export's rows and account filter."""

from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import Client, RequestRefusedError, UnreadableFieldError
from tests.conftest import HttpMock
from tests.documents.export.support import (
    ACCOUNT,
    OPTION_HEADER,
    OPTION_ORDERS_URL,
    files_under,
    load,
    option_leg,
    option_order,
    page,
    query_of,
    read_csv,
    register_pages,
    requested,
)

pytestmark = pytest.mark.unit


def leg_row(order: dict[str, Any], leg: dict[str, Any]) -> list[str]:
    """The row 3.4.16 writes for one leg, every value as the payload holds it."""
    values = [
        order["chain_symbol"],
        leg["expiration_date"],
        leg["strike_price"],
        leg["option_type"],
        leg["side"],
        order["created_at"],
        order["direction"],
        order["quantity"],
        order["type"],
        order["opening_strategy"],
        order["closing_strategy"],
        order["price"],
        order["processed_quantity"],
    ]
    return ["" if value is None else value for value in values]


# The committed history, one row per leg of each filled order


def test_the_committed_history_writes_one_row_per_filled_leg(
    client: Client, http: HttpMock, tmp_path: Path
):
    history = load("get_all_option_orders")
    http.get(OPTION_ORDERS_URL, json=history)

    path = client.export_completed_option_orders(tmp_path, file_name="options")

    filled = [order for order in history["results"] if order["state"] == "filled"]
    rows = read_csv(path)
    assert path == (tmp_path / "options.csv").resolve()
    assert path.is_absolute()
    assert rows[0] == OPTION_HEADER
    assert rows[1:] == [leg_row(order, order["legs"][0]) for order in filled]
    assert len(rows) == 7
    assert {row[2] for row in rows[1:]} == {"178.8085"}
    assert rows[1][1:4] == ["2026-01-02", "178.8085", "put"]
    # The fixture's null opening_strategy is an empty cell.
    assert rows[1][9] == ""
    assert requested(http) == [f"GET {OPTION_ORDERS_URL}"]


# Legs in order, no request to a leg's option URL


def test_each_leg_gets_a_row_with_no_request_per_leg(
    client: Client, http: HttpMock, tmp_path: Path
):
    two_legs = [
        option_leg(side="buy", strike_price="10.0000", option_type="call"),
        option_leg(side="sell", strike_price="12.5000", expiration_date="2026-02-03"),
    ]
    register_pages(
        http,
        OPTION_ORDERS_URL,
        [option_order(1, legs=two_legs)],
        [option_order(2), option_order(3, state="cancelled")],
    )

    rows = read_csv(client.export_completed_option_orders(tmp_path, file_name="options"))

    assert [row[:5] for row in rows[1:]] == [
        ["SYN1", "2026-01-02", "10.0000", "call", "buy"],
        ["SYN1", "2026-02-03", "12.5000", "put", "sell"],
        ["SYN2", "2026-01-02", "178.8085", "put", "sell"],
    ]
    assert requested(http) == [f"GET {OPTION_ORDERS_URL}", f"GET {OPTION_ORDERS_URL}?cursor=2"]


def test_a_filled_order_without_legs_writes_no_row(client: Client, http: HttpMock, tmp_path: Path):
    register_pages(http, OPTION_ORDERS_URL, [option_order(1, legs=[])])

    assert read_csv(client.export_completed_option_orders(tmp_path)) == [OPTION_HEADER]


# Only the orders written are read into models


def test_an_unreadable_order_not_written_stops_nothing(
    client: Client, http: HttpMock, tmp_path: Path
):
    unreadable = option_order(2, state="cancelled", legs=[option_leg(strike_price="x")])
    register_pages(http, OPTION_ORDERS_URL, [option_order(1), unreadable])

    rows = read_csv(client.export_completed_option_orders(tmp_path, file_name="options"))

    assert [row[0] for row in rows[1:]] == ["SYN1"]


@pytest.mark.parametrize(
    ("state", "message"),
    [
        pytest.param(5, r"^OptionOrder\.state: expected a string$", id="state"),
        pytest.param(None, r"^OptionOrder: expected a JSON object$", id="not-an-object"),
    ],
)
def test_an_order_whose_state_cant_be_read_raises(
    client: Client, http: HttpMock, tmp_path: Path, state: object, message: str
):
    record: Any = 5 if state is None else {**option_order(2), "state": state}
    register_pages(http, OPTION_ORDERS_URL, [option_order(1), record])

    with pytest.raises(UnreadableFieldError, match=message):
        client.export_completed_option_orders(tmp_path, file_name="options")

    assert files_under(tmp_path) == []


# account_number filters the history


def test_account_number_is_sent_as_the_history_filter(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_pages(http, OPTION_ORDERS_URL, [], query={"account_numbers": ACCOUNT})

    client.export_completed_option_orders(tmp_path, account_number=ACCOUNT)

    assert query_of(http, 0) == {"account_numbers": ACCOUNT}


def test_without_account_number_no_filter_is_sent(client: Client, http: HttpMock, tmp_path: Path):
    register_pages(http, OPTION_ORDERS_URL, [])

    client.export_completed_option_orders(tmp_path)

    assert query_of(http, 0) == {}


# A failed or unreadable read raises, and no file is written or touched


@pytest.mark.parametrize("failure", ["history-page", "unreadable-leg"])
@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_a_failed_read_raises_and_leaves_the_target_as_it_was(
    client: Client, http: HttpMock, tmp_path: Path, failure: str, existing: bool
):
    error: type[Exception] = RequestRefusedError
    if failure == "history-page":
        first = page([option_order(1)], f"{OPTION_ORDERS_URL}?cursor=2")
        http.get(OPTION_ORDERS_URL, query={}, json=first)
        http.get(OPTION_ORDERS_URL, query={"cursor": "2"}, status=500, body="synthetic")
    else:
        unreadable = option_order(2, legs=[option_leg(strike_price="x")])
        register_pages(http, OPTION_ORDERS_URL, [option_order(1), unreadable])
        error = UnreadableFieldError
    target = tmp_path / "options.csv"
    if existing:
        target.write_bytes(b"kept,as,it,was\r\n")

    with pytest.raises(error):
        client.export_completed_option_orders(tmp_path, file_name="options")

    if existing:
        assert target.read_bytes() == b"kept,as,it,was\r\n"
    else:
        assert files_under(tmp_path) == []
