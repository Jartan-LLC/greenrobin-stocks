"""The stock export's rows, cells, accounts and symbol lookups."""

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import API as API_ROOT, HttpMock
from tests.order_export.support import (
    ACCOUNT,
    DEFAULT_QUERY,
    INSTRUMENTS_URL,
    LISTING,
    ORDERS_URL,
    RECORDED_ACCOUNT,
    STOCK_HEADER,
    account_url,
    answer_listing,
    committed_stock_orders,
    execution,
    files_under,
    instrument_id,
    instrument_record,
    instrument_url,
    page,
    query_of,
    read_csv,
    register_committed_history,
    register_instruments,
    register_pages,
    requested,
    stock_order,
)
from tests.support import ANSWER_CLAUSE, LETTERED_QR9, REMOVED

pytestmark = pytest.mark.unit

ID_1, ID_2, ID_3, ID_4 = (instrument_id(number) for number in range(1, 5))
DEFAULT_READ = f"GET {ORDERS_URL}?account_numbers={RECORDED_ACCOUNT}"


def register_history(http: HttpMock, *pages: list[dict[str, Any]]) -> None:
    """Answer the listing, then the default account's history in ``pages``."""
    answer_listing(http)
    register_pages(http, ORDERS_URL, *pages, query=DEFAULT_QUERY)


def register_symbols(http: HttpMock, symbols: dict[str, str]) -> None:
    """Answer the batched read of ``symbols``' ids (one batch), in order, with one record each."""
    ids = list(symbols)
    register_instruments(http, ids, [instrument_record(i, symbol) for i, symbol in symbols.items()])


def export(client: Client, folder: Path, **options: Any) -> list[list[str]]:
    return read_csv(client.export_completed_stock_orders(folder, file_name="stocks", **options))


# The committed two-page history, its symbols from one batch of ids


def test_the_committed_history_writes_one_row_per_filled_order(
    client: Client, http: HttpMock, tmp_path: Path
):
    orders = committed_stock_orders()
    written = [order for order in orders if order["state"] == "filled"]
    ids = list(dict.fromkeys(order["instrument_id"] for order in written))
    symbols = {identifier: f"SYM{index}" for index, identifier in enumerate(ids)}
    register_committed_history(http)
    register_symbols(http, symbols)

    rows = export(client, tmp_path)

    assert rows[0] == STOCK_HEADER
    assert rows[1:] == [
        [
            symbols[order["instrument_id"]],
            order["last_transaction_at"],
            order["type"],
            order["side"],
            order["fees"],
            order["quantity"],
            order["average_price"],
            RECORDED_ACCOUNT,
        ]
        for order in written
    ]
    assert len(rows) - 1 == len(written) < len(orders)
    calls = requested(http)
    assert len(calls) == 4
    assert calls[:2] == [LISTING, DEFAULT_READ]
    assert calls[2].startswith(f"GET {ORDERS_URL}?cursor=")
    assert calls[3].startswith(f"GET {INSTRUMENTS_URL}?ids=")
    assert query_of(http, 3) == {"ids": ",".join(ids)}


# Which orders are written, and their cells


def test_filled_orders_get_one_row_and_cancelled_ones_one_per_fill(
    client: Client, http: HttpMock, tmp_path: Path
):
    fills = [
        execution(
            timestamp="2026-03-04T05:06:07.000000Z", quantity="0.10000000", price="10.01", fees="9"
        ),
        execution(
            timestamp="2026-03-04T05:06:08.000000Z", quantity="0.20000000", price="10.02", fees="9"
        ),
    ]
    register_history(
        http,
        [
            stock_order(1, cancel=REMOVED, fees="0.01", side="buy", type="limit"),
            stock_order(2, state="cancelled", executions=fills, fees="0.02", side="sell"),
            stock_order(3, state="cancelled", executions=[]),
            stock_order(4, cancel=f"{ORDERS_URL}0dd/cancel/"),
            stock_order(5, state="confirmed"),
        ],
    )
    register_symbols(http, {ID_1: "AAA"})

    rows = export(client, tmp_path)

    assert [row[:-1] for row in rows] == [
        STOCK_HEADER[:-1],
        ["AAA", "2026-01-02T03:04:05.000000Z", "limit", "buy", "0.01", "0.05555555", "1.10000000"],
        ["AAA", "2026-03-04T05:06:07.000000Z", "market", "sell", "0.02", "0.10000000", "10.01"],
        ["AAA", "2026-03-04T05:06:08.000000Z", "market", "sell", "0", "0.20000000", "10.02"],
    ]
    assert [row[-1] for row in rows] == ["account_number", *[RECORDED_ACCOUNT] * 3]


# A cancelled order's fee is written once, on its first fill row


def test_a_cancelled_orders_fee_is_on_its_first_fill_row_alone(
    client: Client, http: HttpMock, tmp_path: Path
):
    fills = [execution(quantity=quantity, fees="0.01") for quantity in ("0.1", "0.2", "0.3")]
    register_history(http, [stock_order(1, state="cancelled", executions=fills, fees="0.03")])
    register_symbols(http, {ID_1: "AAA"})

    rows = export(client, tmp_path)

    assert [(row[4], row[5]) for row in rows[1:]] == [("0.03", "0.1"), ("0", "0.2"), ("0", "0.3")]


def test_the_fees_column_sums_to_the_written_orders_fees(
    client: Client, http: HttpMock, tmp_path: Path
):
    # GIVEN fill fees that don't add up to their order's, so only the order's fee sums right
    orders = [
        stock_order(1, fees="0.01"),
        stock_order(
            2,
            state="cancelled",
            executions=[execution(fees="0.05"), execution(fees="0.05")],
            fees="0.02",
        ),
        stock_order(3, fees="1.25"),
        stock_order(
            4,
            state="cancelled",
            executions=[execution(fees="0"), execution(fees="0"), execution(fees="0")],
            fees="0.30",
        ),
    ]
    register_history(http, orders)
    register_symbols(http, {ID_1: "AAA"})

    rows = export(client, tmp_path)

    assert len(rows) - 1 == 7
    assert sum(Decimal(row[4]) for row in rows[1:]) == Decimal("1.58")


@pytest.mark.parametrize("cancel", [REMOVED, None, ""], ids=["absent", "null", "empty"])
def test_a_filled_order_without_a_cancel_link_is_written(
    client: Client, http: HttpMock, tmp_path: Path, cancel: Any
):
    register_history(http, [stock_order(1, cancel=cancel)])
    register_symbols(http, {ID_1: "AAA"})

    rows = export(client, tmp_path)

    assert [row[0] for row in rows[1:]] == ["AAA"]


def test_a_cancelled_order_without_executions_key_is_not_written(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_history(http, [stock_order(1, state="cancelled", executions=REMOVED)])

    assert export(client, tmp_path) == [STOCK_HEADER]


# Only the orders written are read into models


@pytest.mark.parametrize(
    "other",
    [
        pytest.param({"state": "confirmed"}, id="not-filled"),
        pytest.param({"cancel": f"{ORDERS_URL}0dd/cancel/"}, id="cancellable"),
    ],
)
def test_an_unreadable_order_not_written_stops_nothing(
    client: Client, http: HttpMock, tmp_path: Path, other: dict[str, Any]
):
    register_history(http, [stock_order(1), stock_order(2, average_price="x", **other)])
    register_symbols(http, {ID_1: "AAA"})

    assert [row[0] for row in export(client, tmp_path)[1:]] == ["AAA"]


def test_an_unreadable_cancelled_order_raises(client: Client, http: HttpMock, tmp_path: Path):
    unreadable = stock_order(2, state="cancelled", executions=[execution(price="x")])
    register_history(http, [stock_order(1), unreadable])
    register_symbols(http, {ID_1: "AAA"})

    with pytest.raises(UnreadableFieldError, match=r"^StockOrder\.executions\[0\]\.price: "):
        export(client, tmp_path)

    assert files_under(tmp_path) == []


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        pytest.param(
            "state",
            5,
            rf"^StockOrder\.state: expected a string; {re.escape(ANSWER_CLAUSE)}$",
            id="state",
        ),
        pytest.param(
            "cancel",
            5,
            rf"^StockOrder\.cancel: expected a string; {re.escape(ANSWER_CLAUSE)}$",
            id="cancel",
        ),
        pytest.param(
            None,
            5,
            rf"^StockOrder: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
            id="not-an-object",
        ),
    ],
)
def test_an_order_whose_state_or_cancel_cant_be_read_raises(  # noqa: PLR0913, PLR0917 -- pytest fixtures and cases
    client: Client, http: HttpMock, tmp_path: Path, key: str | None, value: object, message: str
):
    record: Any = value if key is None else {**stock_order(2, state="confirmed"), key: value}
    register_history(http, [stock_order(1), record])
    register_symbols(http, {ID_1: "AAA"})

    with pytest.raises(UnreadableFieldError, match=message):
        export(client, tmp_path)

    assert files_under(tmp_path) == []


# Each cell is the text received, never a converted form


def test_cells_are_the_text_received(client: Client, http: HttpMock, tmp_path: Path):
    register_history(
        http,
        [
            stock_order(
                1, quantity="0.00000000", fees="0", last_transaction_at="2026-01-02T03:04:05Z"
            ),
            stock_order(
                2,
                state="cancelled",
                executions=[execution(timestamp="2026-01-02T03:04:05.000000Z", price="1.50")],
            ),
        ],
    )
    register_symbols(http, {ID_1: "AAA"})

    rows = export(client, tmp_path)

    assert rows[1][1:6] == ["2026-01-02T03:04:05Z", "market", "sell", "0", "0.00000000"]
    assert rows[2][1] == "2026-01-02T03:04:05.000000Z"
    assert rows[2][6] == "1.50"


# A field null or left out is an empty cell


@pytest.mark.parametrize("value", [None, REMOVED], ids=["null", "absent"])
def test_a_missing_field_is_an_empty_cell(
    client: Client, http: HttpMock, tmp_path: Path, value: Any
):
    register_history(http, [stock_order(1, average_price=value, fees=value)])
    register_symbols(http, {ID_1: "AAA"})

    rows = export(client, tmp_path)

    assert rows[1][4] == ""
    assert rows[1][6] == ""
    assert rows[1][5] == "0.05555555"


# No order to write gives the header only, and no lookup


@pytest.mark.parametrize(
    "results",
    [[], [stock_order(1, state="confirmed"), stock_order(2, state="cancelled", executions=[])]],
    ids=["empty", "none-written"],
)
def test_no_order_to_write_gives_the_header_only(
    client: Client, http: HttpMock, tmp_path: Path, results: list[dict[str, Any]]
):
    register_history(http, results)

    path = client.export_completed_stock_orders(tmp_path, file_name="stocks")

    assert path == (tmp_path / "stocks.csv").resolve()
    assert read_csv(path) == [STOCK_HEADER]
    assert requested(http) == [LISTING, DEFAULT_READ]


# One batch of ids, under the batch size, over the written orders' distinct instruments


def test_symbols_come_from_one_batched_read_of_the_written_instruments(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_history(
        http,
        [
            stock_order(1, on_instrument=2),
            stock_order(2, on_instrument=1),
            stock_order(3, on_instrument=2),
            stock_order(4, state="confirmed", on_instrument=4),
        ],
        [stock_order(5, on_instrument=3), stock_order(6, on_instrument=1)],
    )
    # The records come back in another order: they are matched by id.
    register_instruments(
        http,
        [ID_2, ID_1, ID_3],
        [
            instrument_record(ID_3, "CCC"),
            instrument_record(ID_1, "AAA"),
            instrument_record(ID_2, "BBB"),
        ],
    )

    rows = export(client, tmp_path)

    assert [row[0] for row in rows[1:]] == ["BBB", "AAA", "BBB", "CCC", "AAA"]
    batch = [call for call in requested(http) if call.startswith(f"GET {INSTRUMENTS_URL}")]
    assert len(batch) == 1
    assert query_of(http, 3) == {"ids": f"{ID_2},{ID_1},{ID_3}"}
    assert len(http.calls) == 4


def test_a_two_page_batched_answer_sends_two_requests(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_history(http, [stock_order(1, on_instrument=1), stock_order(2, on_instrument=2)])
    register_instruments(
        http, [ID_1, ID_2], [instrument_record(ID_1, "AAA")], [instrument_record(ID_2, "BBB")]
    )

    rows = export(client, tmp_path)

    assert [row[0] for row in rows[1:]] == ["AAA", "BBB"]
    assert requested(http)[2:] == [
        f"GET {INSTRUMENTS_URL}?ids={ID_1}%2C{ID_2}",
        f"GET {INSTRUMENTS_URL}?cursor=2",
    ]


# An unmatched or absent id is read by its instrument URL, each URL once


def test_an_unmatched_or_absent_id_is_read_by_its_url_once(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_history(
        http,
        [
            stock_order(1, on_instrument=1),
            stock_order(2, on_instrument=2),
            stock_order(3, on_instrument=3, instrument_id=REMOVED),
            stock_order(4, on_instrument=2),
        ],
    )
    # A null item: Robinhood's report of an inactive instrument.
    register_instruments(http, [ID_1, ID_2], [instrument_record(ID_1, "AAA"), None])
    http.get(instrument_url(ID_2), json=instrument_record(ID_2, "OLD2"))
    http.get(instrument_url(ID_3), json=instrument_record(ID_3, "OLD3"))

    rows = export(client, tmp_path)

    assert [row[0] for row in rows[1:]] == ["AAA", "OLD2", "OLD3", "OLD2"]
    assert requested(http)[3:] == [f"GET {instrument_url(ID_2)}", f"GET {instrument_url(ID_3)}"]


def test_a_url_answered_404_raises_and_writes_no_file(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_history(http, [stock_order(1, on_instrument=1)])
    register_instruments(http, [ID_1], [None])
    http.get(instrument_url(ID_1), status=404, body="synthetic")

    with pytest.raises(RequestRefusedError) as raised:
        client.export_completed_stock_orders(tmp_path, file_name="stocks")

    assert raised.value.status == 404
    assert files_under(tmp_path) == []


# Gaps in a written order's lookup data raise, with no file


def test_a_matched_instrument_without_a_symbol_raises(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_history(http, [stock_order(1, on_instrument=1)])
    register_instruments(http, [ID_1], [instrument_record(ID_1, None)])

    with pytest.raises(IncompleteResponseError) as raised:
        client.export_completed_stock_orders(tmp_path, file_name="stocks")

    assert raised.value.field == "symbol"
    assert raised.value.subject == ID_1
    assert files_under(tmp_path) == []


def test_an_order_to_read_by_url_without_an_instrument_raises(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_history(http, [stock_order(1, instrument_id=REMOVED, instrument=REMOVED)])

    with pytest.raises(IncompleteResponseError) as raised:
        client.export_completed_stock_orders(tmp_path, file_name="stocks")

    assert raised.value.field == "instrument"
    assert requested(http) == [LISTING, DEFAULT_READ]
    assert files_under(tmp_path) == []


# An unmatched order's instrument link the lookup's rule refuses raises, with no lookup


BAD_LINKS = [
    pytest.param(f"https://example.com/instruments/{ID_1}/", id="off-host"),
    pytest.param(f"http://api.robinhood.com/instruments/{ID_1}/", id="http"),
    pytest.param(f"{API_ROOT}/instruments/{ID_1}/?x=1", id="query"),
    pytest.param(f"{API_ROOT}/instruments/{ID_1}/#x", id="fragment"),
    pytest.param(f"https://user:pw@api.robinhood.com/instruments/{ID_1}/", id="userinfo"),
    pytest.param(f"{API_ROOT}/accounts/{ID_1}/", id="other-path"),
    pytest.param(f"{API_ROOT}/instruments/{ID_1}/extra/", id="longer-path"),
]


@pytest.mark.parametrize("link", BAD_LINKS)
def test_an_unmatched_orders_bad_instrument_link_raises_before_its_lookup(
    client: Client, http: HttpMock, tmp_path: Path, link: str
):
    unmatched = stock_order(2, on_instrument=1, instrument=link)
    register_history(http, [stock_order(1, on_instrument=2), unmatched])
    register_instruments(http, [ID_2, ID_1], [instrument_record(ID_2, "BBB"), None])

    with pytest.raises(UnexpectedResponseError) as raised:
        client.export_completed_stock_orders(tmp_path, file_name="stocks")

    assert str(raised.value) == (
        f"unexpected answer: GET {ORDERS_URL}: an order's instrument isn't an instrument URL the "
        f"library reads; {ANSWER_CLAUSE}"
    )
    assert raised.value.status is None
    assert raised.value.body == unmatched
    assert isinstance(raised.value.__cause__, ValueError)
    assert link not in str(raised.value)
    assert requested(http)[2:] == [f"GET {INSTRUMENTS_URL}?ids={ID_2}%2C{ID_1}"]
    assert files_under(tmp_path) == []


# account_number filters the history, after the listing read


def test_account_number_is_sent_as_the_history_filter(
    client: Client, http: HttpMock, tmp_path: Path
):
    answer_listing(http, RECORDED_ACCOUNT, ACCOUNT)
    register_pages(http, ORDERS_URL, [], query={"account_numbers": ACCOUNT})

    export(client, tmp_path, account_number=ACCOUNT)

    assert requested(http)[0] == LISTING
    assert query_of(http, 1) == {"account_numbers": ACCOUNT}


def test_without_account_number_the_default_account_is_sent(
    client: Client, http: HttpMock, tmp_path: Path
):
    answer_listing(http, RECORDED_ACCOUNT, ACCOUNT)
    register_pages(http, ORDERS_URL, [], query=DEFAULT_QUERY)

    export(client, tmp_path)

    assert requested(http) == [LISTING, DEFAULT_READ]


def test_several_accounts_are_sent_in_one_request(client: Client, http: HttpMock, tmp_path: Path):
    answer_listing(http, RECORDED_ACCOUNT, ACCOUNT)
    register_pages(http, ORDERS_URL, [], query={"account_numbers": f"{ACCOUNT},{RECORDED_ACCOUNT}"})

    export(client, tmp_path, account_number=[ACCOUNT, RECORDED_ACCOUNT])

    assert query_of(http, 1) == {"account_numbers": f"{ACCOUNT},{RECORDED_ACCOUNT}"}
    assert len(http.calls) == 2


def test_an_unlisted_number_raises_after_the_listing_alone(
    client: Client, http: HttpMock, tmp_path: Path
):
    answer_listing(http)

    with pytest.raises(
        ValueError,
        match=r"^account_number\[1\] isn't one of the accounts Robinhood lists for this login$",
    ):
        export(client, tmp_path, account_number=[RECORDED_ACCOUNT, ACCOUNT])

    assert requested(http) == [LISTING]
    assert files_under(tmp_path) == []


# The rows follow the accounts given, each account's orders in history order


def test_the_rows_follow_the_accounts_given(client: Client, http: HttpMock, tmp_path: Path):
    lower = LETTERED_QR9.lower()
    answer_listing(http, RECORDED_ACCOUNT, LETTERED_QR9)
    # The unreadable order the export doesn't write names no account: the sort never reads it.
    skipped = stock_order(9, state="confirmed", account=None, average_price="x")
    register_pages(
        http,
        ORDERS_URL,
        [
            stock_order(1, account=account_url(RECORDED_ACCOUNT)),
            stock_order(2, account=account_url(LETTERED_QR9)),
            skipped,
            stock_order(3, account=account_url(RECORDED_ACCOUNT)),
            stock_order(4, account=account_url(lower)),
        ],
        query={"account_numbers": f"{LETTERED_QR9},{RECORDED_ACCOUNT}"},
    )
    register_symbols(http, {ID_1: "AAA"})

    rows = export(client, tmp_path, account_number=[LETTERED_QR9, RECORDED_ACCOUNT])

    assert [(row[6], row[7]) for row in rows[1:]] == [
        ("2.10000000", LETTERED_QR9),
        ("4.10000000", LETTERED_QR9),
        ("1.10000000", RECORDED_ACCOUNT),
        ("3.10000000", RECORDED_ACCOUNT),
    ]


# A written order of an account not asked for, or naming none, raises with no file


@pytest.mark.parametrize(
    "account",
    [
        pytest.param(account_url(ACCOUNT), id="other-listed-account"),
        pytest.param(account_url("900000009"), id="unlisted-account"),
        pytest.param(None, id="null"),
        pytest.param(REMOVED, id="absent"),
        pytest.param(f"{API_ROOT}/positions/{RECORDED_ACCOUNT}/", id="not-an-account-url"),
    ],
)
def test_a_written_order_of_an_account_not_asked_for_raises(
    client: Client, http: HttpMock, tmp_path: Path, account: Any
):
    answer_listing(http, RECORDED_ACCOUNT, ACCOUNT)
    other = stock_order(2, account=account)
    register_pages(http, ORDERS_URL, [stock_order(1), other], query=DEFAULT_QUERY)
    register_symbols(http, {ID_1: "AAA"})

    with pytest.raises(
        UnexpectedResponseError,
        match=(
            rf"^unexpected answer: GET {ORDERS_URL}: an order names no account, or an account "
            rf"not asked for; {re.escape(ANSWER_CLAUSE)}$"
        ),
    ) as raised:
        export(client, tmp_path)

    assert raised.value.body == other
    assert requested(http) == [LISTING, DEFAULT_READ]
    assert files_under(tmp_path) == []


def test_a_second_request_answered_with_the_first_ones_orders_raises_with_no_file(
    client: Client, http: HttpMock, tmp_path: Path
):
    # GIVEN Robinhood ignoring the filter: the thirteenth account's request answers the
    # first account's orders
    thirteen = tuple(f"9{n:08}" for n in range(1, 14))
    answered = [stock_order(1, account=account_url(thirteen[0]))]
    answer_listing(http, *thirteen)
    register_pages(http, ORDERS_URL, answered, query={"account_numbers": ",".join(thirteen[:12])})
    register_pages(http, ORDERS_URL, answered, query={"account_numbers": thirteen[12]})
    register_symbols(http, {ID_1: "AAA"})

    with pytest.raises(UnexpectedResponseError) as raised:
        export(client, tmp_path, account_number=list(thirteen))

    assert raised.value.body == answered[0]
    assert files_under(tmp_path) == []


def test_an_order_not_written_of_another_account_stops_nothing(
    client: Client, http: HttpMock, tmp_path: Path
):
    register_history(
        http,
        [
            stock_order(1),
            stock_order(2, state="confirmed", account=account_url(ACCOUNT)),
            stock_order(3, state="cancelled", executions=[], account=None),
        ],
    )
    register_symbols(http, {ID_1: "AAA"})

    assert [row[6] for row in export(client, tmp_path)[1:]] == ["1.10000000"]


# A batch of instruments that doesn't match its ids raises with no file


def test_a_batch_that_doesnt_match_its_ids_raises(client: Client, http: HttpMock, tmp_path: Path):
    register_history(http, [stock_order(1, on_instrument=1), stock_order(2, on_instrument=2)])
    register_instruments(http, [ID_1, ID_2], [instrument_record(ID_1, "AAA")])

    with pytest.raises(UnexpectedResponseError):
        export(client, tmp_path)

    assert files_under(tmp_path) == []


# A failed or unreadable read raises, and no file is written or touched


FAILURES = ["history-page", "batched-read", "unreadable-order"]


def register_failure(http: HttpMock, failure: str) -> type[Exception]:
    if failure == "history-page":
        answer_listing(http)
        http.get(
            ORDERS_URL, query=DEFAULT_QUERY, json=page([stock_order(1)], f"{ORDERS_URL}?cursor=2")
        )
        http.get(ORDERS_URL, query={"cursor": "2"}, status=500, body="synthetic")
        return RequestRefusedError
    if failure == "batched-read":
        register_history(http, [stock_order(1)])
        http.get(INSTRUMENTS_URL, status=500, body="synthetic")
        return RequestRefusedError
    register_history(http, [stock_order(1), stock_order(2, average_price="x")])
    return UnreadableFieldError


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_a_failed_read_raises_and_leaves_the_target_as_it_was(
    client: Client, http: HttpMock, tmp_path: Path, failure: str, existing: bool
):
    error = register_failure(http, failure)
    target = tmp_path / "stocks.csv"
    if existing:
        target.write_bytes(b"kept,as,it,was\r\n")

    with pytest.raises(error) as raised:
        client.export_completed_stock_orders(tmp_path, file_name="stocks")

    if isinstance(raised.value, RequestRefusedError):
        assert raised.value.status == 500
        assert raised.value.body == "synthetic"
    if existing:
        assert target.read_bytes() == b"kept,as,it,was\r\n"
    else:
        assert files_under(tmp_path) == []


# A cell that can't be encoded raises before the target is opened


@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_a_cell_that_cant_be_encoded_raises_and_leaves_the_target_as_it_was(
    client: Client, http: HttpMock, tmp_path: Path, existing: bool
):
    # json.dumps escapes the lone surrogate, which the reply's decoding turns back into one.
    reply = json.dumps(page([stock_order(1, side="\ud800")]))
    answer_listing(http)
    http.get(ORDERS_URL, body=reply, headers={"Content-Type": "application/json"})
    register_symbols(http, {ID_1: "AAA"})
    target = tmp_path / "stocks.csv"
    if existing:
        target.write_bytes(b"kept,as,it,was\r\n")

    with pytest.raises(UnicodeEncodeError):
        client.export_completed_stock_orders(tmp_path, file_name="stocks")

    if existing:
        assert target.read_bytes() == b"kept,as,it,was\r\n"
    else:
        assert files_under(tmp_path) == []
