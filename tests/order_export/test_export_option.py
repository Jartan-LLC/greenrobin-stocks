"""The option export's rows, account column and account filter."""

import re
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.order_export.support import (
    ACCOUNT,
    DEFAULT_QUERY,
    LISTING,
    OPTION_HEADER,
    OPTION_ORDERS_URL,
    RECORDED_ACCOUNT,
    answer_listing,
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
from tests.support import ANSWER_CLAUSE, LETTERED_QR9, REMOVED

pytestmark = pytest.mark.unit

DEFAULT_READ = f"GET {OPTION_ORDERS_URL}?account_numbers={RECORDED_ACCOUNT}"


def register_history(http: HttpMock, *pages: list[dict[str, Any]]) -> None:
    """Answer the listing, then the default account's history in ``pages``."""
    answer_listing(http)
    register_pages(http, OPTION_ORDERS_URL, *pages, query=DEFAULT_QUERY)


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
        order["account_number"],
    ]
    return ["" if value is None else value for value in values]


# The committed history, one row per leg of each filled order


def test_the_committed_history_writes_one_row_per_filled_leg(
    client: Client, http: HttpMock, tmp_path: Path
):
    history = load("get_all_option_orders")
    answer_listing(http)
    http.get(OPTION_ORDERS_URL, query=DEFAULT_QUERY, json=history)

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
    assert {row[13] for row in rows[1:]} == {RECORDED_ACCOUNT}
    assert requested(http) == [LISTING, DEFAULT_READ]


# Legs in order, no request to a leg's option URL


def test_each_leg_gets_a_row_with_no_request_per_leg(
    client: Client, http: HttpMock, tmp_path: Path
):
    two_legs = [
        option_leg(side="buy", strike_price="10.0000", option_type="call"),
        option_leg(side="sell", strike_price="12.5000", expiration_date="2026-02-03"),
    ]
    register_history(
        http,
        [option_order(1, legs=two_legs)],
        [option_order(2), option_order(3, state="cancelled", processed_quantity="0.00000")],
    )

    rows = read_csv(client.export_completed_option_orders(tmp_path, file_name="options"))

    assert [row[:5] for row in rows[1:]] == [
        ["SYN1", "2026-01-02", "10.0000", "call", "buy"],
        ["SYN1", "2026-02-03", "12.5000", "put", "sell"],
        ["SYN2", "2026-01-02", "178.8085", "put", "sell"],
    ]
    assert requested(http) == [LISTING, DEFAULT_READ, f"GET {OPTION_ORDERS_URL}?cursor=2"]


def test_a_filled_order_without_legs_writes_no_row(client: Client, http: HttpMock, tmp_path: Path):
    register_history(http, [option_order(1, legs=[])])

    assert read_csv(client.export_completed_option_orders(tmp_path)) == [OPTION_HEADER]


# A final order with fills is written whatever its state, one row per leg


@pytest.mark.parametrize("cancel_url", [REMOVED, None, ""], ids=["absent", "null", "empty"])
def test_a_final_cancelled_order_with_fills_is_written(
    client: Client, http: HttpMock, tmp_path: Path, cancel_url: Any
):
    partial = option_order(
        2,
        state="cancelled",
        cancel_url=cancel_url,
        quantity="3.00000",
        processed_quantity="1.00000",
    )
    register_history(http, [option_order(1), partial])

    rows = read_csv(client.export_completed_option_orders(tmp_path, file_name="options"))

    assert rows[1:] == [
        leg_row(option_order(1), option_leg()),
        leg_row(partial, partial["legs"][0]),
    ]
    assert rows[2][7] == "3.00000"
    assert rows[2][12] == "1.00000"


def test_a_final_order_with_fills_in_two_legs_gets_a_row_per_leg(
    client: Client, http: HttpMock, tmp_path: Path
):
    two_legs = [
        option_leg(side="buy", strike_price="10.0000", option_type="call"),
        option_leg(side="sell", strike_price="12.5000", expiration_date="2026-02-03"),
    ]
    partial = option_order(
        1, state="cancelled", legs=two_legs, quantity="2.00000", processed_quantity="1.00000"
    )
    register_history(http, [partial])

    rows = read_csv(client.export_completed_option_orders(tmp_path, file_name="options"))

    assert rows[1:] == [leg_row(partial, leg) for leg in two_legs]
    assert [row[2:5] for row in rows[1:]] == [
        ["10.0000", "call", "buy"],
        ["12.5000", "put", "sell"],
    ]
    assert [row[12] for row in rows[1:]] == ["1.00000", "1.00000"]


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"processed_quantity": "0.00000"}, id="cancelled-no-fills"),
        pytest.param({"processed_quantity": REMOVED}, id="cancelled-quantity-absent"),
        pytest.param({"processed_quantity": None}, id="cancelled-quantity-null"),
        pytest.param({"processed_quantity": ""}, id="cancelled-quantity-empty"),
        pytest.param(
            {
                "state": "partially_filled",
                "cancel_url": f"{OPTION_ORDERS_URL}0e7/cancel/",
                "processed_quantity": "1.00000",
            },
            id="partly-filled-still-cancellable",
        ),
        # A cancellable order is passed over before its quantity is read.
        pytest.param(
            {
                "state": "partially_filled",
                "cancel_url": f"{OPTION_ORDERS_URL}0e7/cancel/",
                "processed_quantity": "x",
            },
            id="cancellable-quantity-unreadable",
        ),
    ],
)
def test_an_order_without_fills_or_still_cancellable_is_not_written(
    client: Client, http: HttpMock, tmp_path: Path, overrides: dict[str, Any]
):
    fields: dict[str, Any] = {"state": "cancelled", "cancel_url": None, **overrides}
    left_out = option_order(2, **fields)
    register_history(http, [option_order(1), left_out])

    rows = read_csv(client.export_completed_option_orders(tmp_path, file_name="options"))

    assert [row[0] for row in rows[1:]] == ["SYN1"]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        pytest.param(
            {"processed_quantity": "x"},
            rf"^OptionOrder\.processed_quantity: expected a decimal number; {re.escape(ANSWER_CLAUSE)}$",
            id="processed_quantity",
        ),
        pytest.param(
            {"cancel_url": 5},
            rf"^OptionOrder\.cancel_url: expected a string; {re.escape(ANSWER_CLAUSE)}$",
            id="cancel_url",
        ),
    ],
)
def test_a_final_order_whose_deciding_field_cant_be_read_raises_with_no_file(
    client: Client, http: HttpMock, tmp_path: Path, overrides: dict[str, Any], message: str
):
    unreadable = option_order(2, state="cancelled", **overrides)
    register_history(http, [option_order(1), unreadable])

    with pytest.raises(UnreadableFieldError, match=message) as raised:
        client.export_completed_option_orders(tmp_path, file_name="options")

    assert raised.value.model == "OptionOrder"
    assert raised.value.path == next(iter(overrides))
    assert files_under(tmp_path) == []


# Only the orders written are read into models


def test_an_unreadable_order_not_written_stops_nothing(
    client: Client, http: HttpMock, tmp_path: Path
):
    unreadable = option_order(
        2, state="cancelled", processed_quantity="0.00000", legs=[option_leg(strike_price="x")]
    )
    register_history(http, [option_order(1), unreadable])

    rows = read_csv(client.export_completed_option_orders(tmp_path, file_name="options"))

    assert [row[0] for row in rows[1:]] == ["SYN1"]


@pytest.mark.parametrize(
    ("state", "message"),
    [
        pytest.param(
            5, rf"^OptionOrder\.state: expected a string; {re.escape(ANSWER_CLAUSE)}$", id="state"
        ),
        pytest.param(
            None,
            rf"^OptionOrder: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
            id="not-an-object",
        ),
    ],
)
def test_an_order_whose_state_cant_be_read_raises(
    client: Client, http: HttpMock, tmp_path: Path, state: object, message: str
):
    record: Any = 5 if state is None else {**option_order(2), "state": state}
    register_history(http, [option_order(1), record])

    with pytest.raises(UnreadableFieldError, match=message):
        client.export_completed_option_orders(tmp_path, file_name="options")

    assert files_under(tmp_path) == []


# account_number filters the history, after the listing read


def test_account_number_is_sent_as_the_history_filter(
    client: Client, http: HttpMock, tmp_path: Path
):
    answer_listing(http, RECORDED_ACCOUNT, ACCOUNT)
    register_pages(http, OPTION_ORDERS_URL, [], query={"account_numbers": ACCOUNT})

    client.export_completed_option_orders(tmp_path, account_number=ACCOUNT)

    assert requested(http)[0] == LISTING
    assert query_of(http, 1) == {"account_numbers": ACCOUNT}


def test_without_account_number_the_default_account_is_sent(
    client: Client, http: HttpMock, tmp_path: Path
):
    answer_listing(http, RECORDED_ACCOUNT, ACCOUNT)
    register_pages(http, OPTION_ORDERS_URL, [], query=DEFAULT_QUERY)

    client.export_completed_option_orders(tmp_path)

    assert requested(http) == [LISTING, DEFAULT_READ]


def test_an_unlisted_number_raises_after_the_listing_alone(
    client: Client, http: HttpMock, tmp_path: Path
):
    answer_listing(http)

    with pytest.raises(
        ValueError,
        match=r"^account_number isn't one of the accounts Robinhood lists for this login$",
    ):
        client.export_completed_option_orders(tmp_path, account_number=ACCOUNT)

    assert requested(http) == [LISTING]
    assert files_under(tmp_path) == []


# Several accounts: one read each, in the order given, the rows following


def test_each_account_given_is_read_in_turn_and_its_rows_follow(
    client: Client, http: HttpMock, tmp_path: Path
):
    answer_listing(http, RECORDED_ACCOUNT, LETTERED_QR9)
    letters = [
        option_order(1, account_number=LETTERED_QR9),
        option_order(2, account_number=LETTERED_QR9.lower()),
    ]
    register_pages(http, OPTION_ORDERS_URL, letters, query={"account_numbers": LETTERED_QR9})
    register_pages(http, OPTION_ORDERS_URL, [option_order(3)], query=DEFAULT_QUERY)

    rows = read_csv(
        client.export_completed_option_orders(
            tmp_path, file_name="options", account_number=[LETTERED_QR9, RECORDED_ACCOUNT]
        )
    )

    assert [(row[0], row[13]) for row in rows[1:]] == [
        ("SYN1", LETTERED_QR9),
        ("SYN2", LETTERED_QR9),
        ("SYN3", RECORDED_ACCOUNT),
    ]
    assert requested(http) == [
        LISTING,
        f"GET {OPTION_ORDERS_URL}?account_numbers={LETTERED_QR9}",
        DEFAULT_READ,
    ]


# A written order of an account not asked for, or naming none, raises with no file


@pytest.mark.parametrize(
    "account",
    [
        pytest.param(ACCOUNT, id="other-listed-account"),
        pytest.param("900000009", id="unlisted-account"),
        pytest.param(None, id="null"),
        pytest.param(REMOVED, id="absent"),
    ],
)
def test_a_written_order_of_an_account_not_asked_for_raises(
    client: Client, http: HttpMock, tmp_path: Path, account: Any
):
    answer_listing(http, RECORDED_ACCOUNT, ACCOUNT)
    other = option_order(2, account_number=account)
    register_pages(http, OPTION_ORDERS_URL, [option_order(1), other], query=DEFAULT_QUERY)

    with pytest.raises(
        UnexpectedResponseError,
        match=(
            rf"^unexpected answer: GET {OPTION_ORDERS_URL}: an order is of an account not asked "
            rf"for, or names none; {re.escape(ANSWER_CLAUSE)}$"
        ),
    ) as raised:
        client.export_completed_option_orders(tmp_path, file_name="options")

    assert raised.value.body == other
    assert files_under(tmp_path) == []


def test_two_reads_answered_with_the_same_orders_raise_with_no_file(
    client: Client, http: HttpMock, tmp_path: Path
):
    # GIVEN Robinhood ignoring the filter: both accounts' reads answer the default's orders
    answered = [option_order(1)]
    answer_listing(http, RECORDED_ACCOUNT, ACCOUNT)
    register_pages(http, OPTION_ORDERS_URL, answered, query=DEFAULT_QUERY)
    register_pages(http, OPTION_ORDERS_URL, answered, query={"account_numbers": ACCOUNT})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.export_completed_option_orders(
            tmp_path, file_name="options", account_number=[RECORDED_ACCOUNT, ACCOUNT]
        )

    assert raised.value.body == answered[0]
    assert files_under(tmp_path) == []


def test_an_order_not_written_of_another_account_stops_nothing(
    client: Client, http: HttpMock, tmp_path: Path
):
    not_written = option_order(
        2, state="cancelled", processed_quantity="0.00000", account_number=ACCOUNT
    )
    register_history(http, [option_order(1), not_written])

    rows = read_csv(client.export_completed_option_orders(tmp_path, file_name="options"))

    assert [row[0] for row in rows[1:]] == ["SYN1"]


# A failed or unreadable read raises, and no file is written or touched


@pytest.mark.parametrize("failure", ["history-page", "unreadable-leg"])
@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_a_failed_read_raises_and_leaves_the_target_as_it_was(
    client: Client, http: HttpMock, tmp_path: Path, failure: str, existing: bool
):
    error: type[Exception] = RequestRefusedError
    if failure == "history-page":
        first = page([option_order(1)], f"{OPTION_ORDERS_URL}?cursor=2")
        answer_listing(http)
        http.get(OPTION_ORDERS_URL, query=DEFAULT_QUERY, json=first)
        http.get(OPTION_ORDERS_URL, query={"cursor": "2"}, status=500, body="synthetic")
    else:
        unreadable = option_order(2, legs=[option_leg(strike_price="x")])
        register_history(http, [option_order(1), unreadable])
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
