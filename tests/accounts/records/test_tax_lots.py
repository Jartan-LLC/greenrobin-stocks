"""A stock's open tax lots, and the lots a sell order selected or closed (GitHub issue 73).

Every public case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the
exact requests sent, in order; ``check_order_id`` is called directly.
"""

import datetime
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    ClosedTaxLot,
    DefaultAccountError,
    IncompleteResponseError,
    RequestRefusedError,
    SelectedTaxLot,
    TaxLot,
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from greenrobin_stocks._models.base import build, declared_fields
from greenrobin_stocks._orders.ids import check_order_id
from tests.accounts.records.lot_support import (
    INSTRUMENT_ID,
    INSTRUMENT_REQUEST,
    OPEN_LOT_QUERY,
    ORDER_ID,
    SYMBOL,
    answer_instrument,
    answer_positions,
    closed_lot,
    open_lot,
    open_lots_request,
    open_lots_url,
    order_lot_query,
    order_lots_request,
    order_lots_url,
    positions_request,
    selected_lot,
)
from tests.accounts.records.support import (
    CLOSED_LOT_UNNAMED,
    FIRST,
    LISTING_REQUEST,
    NUMBERS,
    SECOND,
    THIRD,
    Request,
    accounts,
    answer_listing,
    answer_pages,
    default_last,
    get,
    marked,
    page,
    sent,
)
from tests.conftest import HttpMock
from tests.declared_keys import assert_in_raw_only, assert_kept_in_raw, declared_kinds
from tests.request.leak_check import leak_check
from tests.support import ANSWER_CLAUSE, LETTERED, LETTERED_LOWER, REMOVED, edited, order_id_refusal

pytestmark = pytest.mark.unit

REFUSED_NUMBERS = [
    pytest.param("", ValueError, id="empty"),
    pytest.param("../orders", ValueError, id="path"),
    pytest.param(12345, TypeError, id="int"),
]
REFUSED_ORDER_IDS = [
    pytest.param("", ValueError, id="empty"),
    pytest.param("a/b", ValueError, id="slash"),
    pytest.param("..\\x", ValueError, id="backslash"),
    pytest.param("a?b", ValueError, id="question-mark"),
    pytest.param("a#b", ValueError, id="hash"),
    pytest.param("a\tb", ValueError, id="tab"),
    pytest.param("a\nb", ValueError, id="newline"),
    pytest.param("a\x00b", ValueError, id="nul"),
    pytest.param("a b", ValueError, id="space"),
    pytest.param(".", ValueError, id="dot"),
    pytest.param("..", ValueError, id="dot-dot"),
    pytest.param("a.b", ValueError, id="inner-dot"),
    pytest.param("%2e%2e", ValueError, id="percent-encoded"),
    pytest.param("a\u00e9", ValueError, id="non-ascii-letter"),
    pytest.param(None, TypeError, id="none"),
]
NO_SINGLE_DEFAULT = [
    pytest.param((False, False, False), id="none"),
    pytest.param((True, True, False), id="two"),
]
# Strings a listing could hold for the default's number, each failing the account-number rule.
UNUSABLE_LISTED_NUMBERS = [
    pytest.param("800000001?x=1", id="query"),
    pytest.param("../orders", id="path"),
    pytest.param("AB 12", id="space"),
]
UNUSABLE_LISTED_NUMBER = (
    f"Account.account_number: expected a string of ASCII letters and digits; {ANSWER_CLAUSE}"
)
# get_tax_lots' sequence refusals: (the argument, built afresh; the error; its message's start)
REFUSED_SEQUENCES = [
    pytest.param(lambda: {FIRST}, TypeError, "account_number must be ", id="set"),
    pytest.param(
        lambda: (n for n in [FIRST]), TypeError, "account_number must be ", id="generator"
    ),
    pytest.param(list, ValueError, "account_number must name ", id="empty-list"),
    pytest.param(lambda: [FIRST, 5], TypeError, "account_number[1] must be ", id="int-entry"),
    pytest.param(lambda: (FIRST, "a/b"), ValueError, "account_number[1] must be ", id="bad-entry"),
]
NOT_ASKED = (
    "unexpected answer: GET https://api.robinhood.com/tax_lots/open/{id}/{id}/: a lot names no "
    f"account, or an account not asked for; {ANSWER_CLAUSE}"
)
ORDER_READS = [
    pytest.param(("get_selected_tax_lots", "selected"), id="selected"),
    pytest.param(("get_closed_tax_lots", "closed"), id="closed"),
]
OrderRead = tuple[str, str]
# The open lots


def test_open_lots_resolve_look_up_the_instrument_then_read_the_lots(
    client: Client, http: HttpMock
):
    lots = [open_lot(1), open_lot(2)]
    answer_listing(http, default_last())
    answer_positions(http, FIRST)
    answer_instrument(http)
    answer_pages(http, open_lots_url(FIRST), lots, **OPEN_LOT_QUERY)

    result = client.get_tax_lots(SYMBOL)

    assert all(isinstance(lot, TaxLot) for lot in result)
    assert [lot.raw for lot in result] == lots
    assert sent(http) == [
        LISTING_REQUEST,
        positions_request(FIRST),
        INSTRUMENT_REQUEST,
        open_lots_request(FIRST),
    ]


def test_a_given_number_goes_in_the_path_after_the_listing(client: Client, http: HttpMock):
    answer_listing(http, accounts())
    answer_positions(http, SECOND)
    answer_instrument(http)
    answer_pages(http, open_lots_url(SECOND), [open_lot(1, SECOND)], **OPEN_LOT_QUERY)

    result = client.get_tax_lots(" abcd ", account_number=SECOND)

    assert [lot.account_number for lot in result] == [SECOND]
    assert sent(http) == [
        LISTING_REQUEST,
        positions_request(SECOND),
        INSTRUMENT_REQUEST,
        open_lots_request(SECOND),
    ]


def test_a_list_reads_each_accounts_lots_once_after_one_lookup_in_the_order_given(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())
    answer_positions(http, SECOND)
    answer_positions(http, FIRST)
    answer_instrument(http)
    answer_pages(http, open_lots_url(SECOND), [open_lot(1, SECOND)], **OPEN_LOT_QUERY)
    answer_pages(http, open_lots_url(FIRST), [open_lot(2), open_lot(3)], **OPEN_LOT_QUERY)

    result = client.get_tax_lots(SYMBOL, account_number=[SECOND, FIRST, SECOND])

    assert [lot.open_lot_id for lot in result] == ["OL-0001", "OL-0002", "OL-0003"]
    assert sent(http) == [
        LISTING_REQUEST,
        positions_request(SECOND),
        positions_request(FIRST),
        INSTRUMENT_REQUEST,
        open_lots_request(SECOND),
        open_lots_request(FIRST),
    ]


@pytest.mark.parametrize(
    ("owner", "given"),
    [
        pytest.param(THIRD, None, id="default-asked"),
        pytest.param(THIRD, [FIRST, SECOND], id="list-asked"),
        pytest.param(REMOVED, None, id="absent"),
        pytest.param(None, [FIRST], id="null"),
    ],
)
def test_a_lot_of_an_account_not_asked_for_or_naming_none_raises(
    client: Client, http: HttpMock, owner: object, given: list[str] | None
):
    stray = edited(open_lot(2), account_number=owner)
    asked = given or [FIRST]
    answer_listing(http, accounts())
    for number in asked:
        answer_positions(http, number)
    answer_instrument(http)
    answer_pages(http, open_lots_url(FIRST), [open_lot(1), stray], **OPEN_LOT_QUERY)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_tax_lots(SYMBOL, account_number=given)

    assert str(raised.value) == NOT_ASKED
    assert raised.value.status is None
    assert raised.value.body == stray
    assert sent(http) == [
        LISTING_REQUEST,
        *[positions_request(number) for number in asked],
        INSTRUMENT_REQUEST,
        open_lots_request(FIRST),
    ]


def test_two_reads_answered_with_the_same_lots_raise_and_never_return_them_twice(
    client: Client, http: HttpMock
):
    # GIVEN Robinhood answering SECOND's read with FIRST's lots
    answer_listing(http, accounts())
    answer_positions(http, FIRST)
    answer_positions(http, SECOND)
    answer_instrument(http)
    answer_pages(http, open_lots_url(FIRST), [open_lot(1), open_lot(2)], **OPEN_LOT_QUERY)
    answer_pages(http, open_lots_url(SECOND), [open_lot(1), open_lot(2)], **OPEN_LOT_QUERY)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_tax_lots(SYMBOL, account_number=[FIRST, SECOND])

    assert str(raised.value) == NOT_ASKED
    assert raised.value.body == open_lot(1)
    assert sent(http) == [
        LISTING_REQUEST,
        positions_request(FIRST),
        positions_request(SECOND),
        INSTRUMENT_REQUEST,
        open_lots_request(FIRST),
        open_lots_request(SECOND),
    ]


@pytest.mark.parametrize("read", ORDER_READS)
def test_the_order_lot_reads_refuse_a_lot_of_another_account_or_none(
    client: Client, http: HttpMock, read: OrderRead
):
    method, kind = read
    lots = [
        edited(selected_lot(1) if kind == "selected" else closed_lot(1), account_number=REMOVED),
        selected_lot(2, THIRD) if kind == "selected" else closed_lot(2, THIRD),
    ]
    answer_listing(http, accounts())
    answer_pages(http, order_lots_url(kind), lots, **order_lot_query(FIRST))

    with pytest.raises(UnexpectedResponseError) as raised:
        getattr(client, method)(ORDER_ID)

    assert raised.value.status is None
    assert raised.value.body == lots[0]
    assert sent(http) == [LISTING_REQUEST, order_lots_request(kind, FIRST)]


def test_an_open_lot_reads_its_kinds(client: Client, http: HttpMock):
    entry = open_lot(1)
    answer_listing(http, accounts())
    answer_positions(http, FIRST)
    answer_instrument(http)
    answer_pages(http, open_lots_url(FIRST), [entry], **OPEN_LOT_QUERY)

    [lot] = client.get_tax_lots(SYMBOL, account_number=FIRST)

    for name in (
        "quantity",
        "quantity_available",
        "book_cost_basis",
        "tax_cost_basis",
        "book_proceeds",
        "cost_per_share",
    ):
        value = getattr(lot, name)
        assert isinstance(value, Decimal), name
        assert value == Decimal(entry[name]), name
    assert lot.quantity == Decimal("1.50000000")
    assert lot.instrument_id == INSTRUMENT_ID
    assert lot.is_selectable is True
    for name in ("open_lot_id", "account_number", "open_tran_type", "term"):
        assert getattr(lot, name) == entry[name], name
    assert lot.open_date == datetime.date(2026, 1, 2)
    assert lot.raw == entry


# Every refusal stops before the tax-lot request


def test_an_unknown_symbol_raises_with_no_tax_lot_request(client: Client, http: HttpMock):
    answer_listing(http, default_last())
    answer_positions(http, FIRST)
    answer_instrument(http, known=False)

    with pytest.raises(UnknownSymbolError) as excinfo:
        client.get_tax_lots(SYMBOL)

    assert excinfo.value.symbol == SYMBOL
    assert sent(http) == [LISTING_REQUEST, positions_request(FIRST), INSTRUMENT_REQUEST]


@pytest.mark.parametrize("markers", NO_SINGLE_DEFAULT)
def test_no_single_default_raises_with_no_lookup_and_no_tax_lot_request(
    client: Client, http: HttpMock, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        client.get_tax_lots(SYMBOL)

    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize("number", UNUSABLE_LISTED_NUMBERS)
def test_a_listed_default_number_failing_the_rule_raises_with_no_further_request(
    client: Client, http: HttpMock, number: str
):
    first, *rest = accounts()
    answer_listing(http, [edited(first, account_number=number), *rest])

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_tax_lots(SYMBOL)

    assert str(raised.value) == UNUSABLE_LISTED_NUMBER
    assert raised.value.__context__ is None
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(("value", "error"), REFUSED_NUMBERS)
def test_a_refused_number_raises_before_any_request(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be "):
        client.get_tax_lots(SYMBOL, account_number=value)

    assert http.calls == []


@pytest.mark.parametrize(("value", "error", "message"), REFUSED_SEQUENCES)
def test_a_refused_sequence_raises_before_any_request(
    client: Client,
    http: HttpMock,
    value: Callable[[], object],
    error: type[Exception],
    message: str,
):
    with pytest.raises(error) as raised:
        client.get_tax_lots(SYMBOL, account_number=value())  # pyright: ignore[reportArgumentType] -- refused forms

    assert str(raised.value).startswith(message)
    assert http.calls == []


def test_an_unlisted_entry_raises_naming_its_index_before_the_lookup(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())

    with pytest.raises(
        ValueError, match=r"^account_number\[1\] isn't one of the accounts"
    ) as raised:
        client.get_tax_lots(SYMBOL, account_number=[FIRST, "900000009"])

    for number in (*NUMBERS, "900000009"):
        assert number not in str(raised.value)
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    ("value", "error"),
    [
        pytest.param("   ", ValueError, id="whitespace"),
        pytest.param("AB,CD", ValueError, id="comma"),
        pytest.param(5, TypeError, id="int"),
    ],
)
def test_a_bad_symbol_raises_before_any_request(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^symbol "):
        client.get_tax_lots(value)

    assert http.calls == []


def test_an_instrument_with_no_id_raises_with_no_tax_lot_request(client: Client, http: HttpMock):
    answer_listing(http, accounts())
    answer_positions(http, SECOND)
    answer_instrument(http, with_id=False)

    with pytest.raises(IncompleteResponseError) as raised:
        client.get_tax_lots(SYMBOL, account_number=SECOND)

    assert (raised.value.field, raised.value.subject) == ("id", SYMBOL)
    assert sent(http) == [LISTING_REQUEST, positions_request(SECOND), INSTRUMENT_REQUEST]


def test_an_open_lots_order_id_stays_in_raw_only(client: Client, http: HttpMock):
    entry = open_lot(1)
    answer_listing(http, accounts())
    answer_positions(http, FIRST)
    answer_instrument(http)
    answer_pages(http, open_lots_url(FIRST), [entry], **OPEN_LOT_QUERY)

    [lot] = client.get_tax_lots(SYMBOL, account_number=FIRST)

    assert_in_raw_only(TaxLot, lot, {"order_id": entry["order_id"]})


# The lots an order selected or closed


@pytest.mark.parametrize("read", ORDER_READS)
def test_order_lots_resolve_the_default_then_read_the_lots(
    client: Client, http: HttpMock, read: OrderRead
):
    method, kind = read
    lots = [selected_lot(1), selected_lot(2)] if kind == "selected" else [closed_lot(1)]
    answer_listing(http, default_last())
    answer_pages(http, order_lots_url(kind), lots, **order_lot_query(FIRST))

    result = getattr(client, method)(ORDER_ID)

    assert [lot.raw for lot in result] == lots
    assert sent(http) == [LISTING_REQUEST, order_lots_request(kind, FIRST)]


@pytest.mark.parametrize("read", ORDER_READS)
@pytest.mark.parametrize("given", [LETTERED, LETTERED_LOWER], ids=["as-listed", "other-case"])
def test_a_given_number_goes_in_the_query_after_the_listing_in_the_listings_spelling(
    client: Client, http: HttpMock, read: OrderRead, given: str
):
    method, kind = read
    first, second, third = accounts()
    answer_listing(http, [first, edited(second, account_number=LETTERED), third])
    answer_pages(http, order_lots_url(kind), [], **order_lot_query(LETTERED))

    assert getattr(client, method)(ORDER_ID, account_number=given) == []
    assert sent(http) == [LISTING_REQUEST, order_lots_request(kind, LETTERED)]


@pytest.mark.parametrize("read", ORDER_READS)
def test_an_unlisted_number_raises_value_error_with_no_tax_lot_request(
    client: Client, http: HttpMock, read: OrderRead
):
    answer_listing(http, accounts())

    with pytest.raises(ValueError, match=r"^account_number isn't one of the accounts") as raised:
        getattr(client, read[0])(ORDER_ID, account_number="900000009")

    assert "900000009" not in str(raised.value)
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize("read", ORDER_READS)
@pytest.mark.parametrize("markers", NO_SINGLE_DEFAULT)
def test_order_lots_with_no_single_default_send_no_tax_lot_request(
    client: Client, http: HttpMock, read: OrderRead, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        getattr(client, read[0])(ORDER_ID)

    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize("read", ORDER_READS)
@pytest.mark.parametrize("number", UNUSABLE_LISTED_NUMBERS)
def test_order_lots_with_a_listed_default_number_failing_the_rule_send_no_tax_lot_request(
    client: Client, http: HttpMock, read: OrderRead, number: str
):
    first, *rest = accounts()
    answer_listing(http, [edited(first, account_number=number), *rest])

    with pytest.raises(UnreadableFieldError) as raised:
        getattr(client, read[0])(ORDER_ID)

    assert str(raised.value) == UNUSABLE_LISTED_NUMBER
    assert raised.value.__context__ is None
    assert sent(http) == [LISTING_REQUEST]


# Robinhood's answer when the order's lots weren't chosen (first-in-first-out, or none).
UNCHOSEN_LOTS = ["non-supported order tax selection type for order"]


@pytest.mark.parametrize("read", ORDER_READS)
def test_an_order_whose_lots_werent_chosen_is_refused_after_one_lot_read(
    client: Client, http: HttpMock, read: OrderRead
):
    method, kind = read
    answer_listing(http, accounts())
    http.get(order_lots_url(kind), query=order_lot_query(SECOND), status=400, json=UNCHOSEN_LOTS)

    with pytest.raises(RequestRefusedError) as raised:
        getattr(client, method)(ORDER_ID, account_number=SECOND)

    assert (raised.value.status, raised.value.body) == (400, UNCHOSEN_LOTS)
    assert sent(http) == [LISTING_REQUEST, order_lots_request(kind, SECOND)]


def test_a_selected_lot_reads_its_kinds(client: Client, http: HttpMock):
    entry = selected_lot(1, SECOND)
    answer_listing(http, accounts())
    answer_pages(http, order_lots_url("selected"), [entry], **order_lot_query(SECOND))

    [lot] = client.get_selected_tax_lots(ORDER_ID, account_number=SECOND)

    assert isinstance(lot, SelectedTaxLot)
    for name in ("original_quantity", "active_quantity"):
        value = getattr(lot, name)
        assert isinstance(value, Decimal), name
        assert value == Decimal(entry[name]), name
    assert lot.instrument_id == INSTRUMENT_ID
    assert lot.order_id == ORDER_ID
    for name in ("id", "open_lot_id", "account_number", "term"):
        assert getattr(lot, name) == entry[name], name
    assert lot.tax_lot_open_date == datetime.date(2025, 1, 2)
    assert lot.raw == entry


def test_a_selected_lots_basis_per_share_stays_in_raw_named_in_the_docstring(
    client: Client, http: HttpMock
):
    entry = selected_lot(1, SECOND)
    answer_listing(http, accounts())
    answer_pages(http, order_lots_url("selected"), [entry], **order_lot_query(SECOND))

    [lot] = client.get_selected_tax_lots(ORDER_ID, account_number=SECOND)

    sent = {"tax_cost_basis_per_share": entry["tax_cost_basis_per_share"]}
    assert_kept_in_raw(SelectedTaxLot, lot, sent)


def test_a_closed_lot_keeps_its_object_in_raw(client: Client, http: HttpMock):
    entry = closed_lot(1, SECOND)
    answer_listing(http, accounts())
    answer_pages(http, order_lots_url("closed"), [entry], **order_lot_query(SECOND))

    [lot] = client.get_closed_tax_lots(ORDER_ID, account_number=SECOND)

    assert isinstance(lot, ClosedTaxLot)
    assert lot.raw == entry


# The closed lot's keys: each declared one is read with the kind the open lot gives its name.
CLOSED_LOT_TEXT = ("account_number", "open_lot_id", "open_tran_type", "term")
CLOSED_LOT_NUMBERS = ("book_cost_basis", "book_proceeds", "quantity", "tax_cost_basis")


def test_a_closed_lot_reads_its_kinds(client: Client, http: HttpMock):
    entry = closed_lot(1, SECOND)
    answer_listing(http, accounts())
    answer_pages(http, order_lots_url("closed"), [entry], **order_lot_query(SECOND))

    [lot] = client.get_closed_tax_lots(ORDER_ID, account_number=SECOND)

    for name in CLOSED_LOT_NUMBERS:
        value = getattr(lot, name)
        assert isinstance(value, Decimal), name
        assert str(value) == entry[name], name
    for name in CLOSED_LOT_TEXT:
        assert getattr(lot, name) == entry[name], name
    assert lot.open_date == datetime.date(2026, 1, 2)
    assert lot.instrument_id == INSTRUMENT_ID


def test_a_closed_lot_declares_each_key_with_the_open_lots_kind():
    closed, open_ = declared_kinds(ClosedTaxLot), declared_kinds(TaxLot)

    assert set(declared_fields(ClosedTaxLot)) == {
        *CLOSED_LOT_TEXT,
        *CLOSED_LOT_NUMBERS,
        "instrument_id",
        "open_date",
    }
    for name, kind in closed.items():
        assert name in open_, name
        assert kind is open_[name], name


def test_a_closed_lots_unread_keys_stay_in_raw():
    entry = closed_lot(1)

    lot = build(ClosedTaxLot, entry)

    assert_kept_in_raw(ClosedTaxLot, lot, {"cost_per_share": None, "is_wash_sale": None})
    assert_in_raw_only(ClosedTaxLot, lot, {name: entry[name] for name in CLOSED_LOT_UNNAMED})


# The order-id rule


@pytest.mark.parametrize("read", ORDER_READS)
@pytest.mark.parametrize(("value", "error"), REFUSED_ORDER_IDS)
def test_a_refused_order_id_raises_before_any_request(
    client: Client, http: HttpMock, read: OrderRead, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^order_id must be "):
        getattr(client, read[0])(value)

    assert http.calls == []


@pytest.mark.parametrize("read", ORDER_READS)
@pytest.mark.parametrize(("value", "error"), REFUSED_NUMBERS)
def test_order_lots_refuse_a_bad_number_before_any_request(
    client: Client, http: HttpMock, read: OrderRead, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be "):
        getattr(client, read[0])(ORDER_ID, account_number=value)

    assert http.calls == []


@pytest.mark.parametrize(("value", "error"), REFUSED_ORDER_IDS)
def test_check_order_id_refuses_showing_the_value_or_its_type(value: Any, error: type[Exception]):
    with pytest.raises(error) as excinfo:
        check_order_id(value)

    if isinstance(value, str):
        expected = order_id_refusal(value)
    else:
        expected = f"order_id must be a str, not {type(value).__name__}"
    assert str(excinfo.value) == expected


@pytest.mark.parametrize("value", [ORDER_ID, ORDER_ID.upper(), "ABC-123", "-"])
def test_check_order_id_returns_an_accepted_id_unchanged(value: str):
    assert check_order_id(value) == value


# Pages, failures, empty answers and unreadable lots, for each read


@dataclass(frozen=True)
class LotRead:
    """One of the three reads, called with ``SECOND``: the listing, then its own requests."""

    method: str
    args: tuple[str, ...]
    url: str
    query: dict[str, str]
    lot: Callable[[int, str], dict[str, Any]]
    model: type
    first_requests: tuple[Request, ...] = ()

    def call(self, client: Client) -> list[Any]:
        return getattr(client, self.method)(*self.args, account_number=SECOND)

    def prepare(self, http: HttpMock) -> None:
        answer_listing(http, accounts())
        if self.first_requests:
            answer_positions(http, SECOND)
            answer_instrument(http)


LOT_READS = [
    pytest.param(
        LotRead(
            "get_tax_lots",
            (SYMBOL,),
            open_lots_url(SECOND),
            OPEN_LOT_QUERY,
            open_lot,
            TaxLot,
            (positions_request(SECOND), INSTRUMENT_REQUEST),
        ),
        id="open",
    ),
    pytest.param(
        LotRead(
            "get_selected_tax_lots",
            (ORDER_ID,),
            order_lots_url("selected"),
            order_lot_query(SECOND),
            selected_lot,
            SelectedTaxLot,
        ),
        id="selected",
    ),
    pytest.param(
        LotRead(
            "get_closed_tax_lots",
            (ORDER_ID,),
            order_lots_url("closed"),
            order_lot_query(SECOND),
            closed_lot,
            ClosedTaxLot,
        ),
        id="closed",
    ),
]


@pytest.mark.parametrize("read", LOT_READS)
def test_two_pages_give_both_pages_lots_in_order(client: Client, http: HttpMock, read: LotRead):
    lots = [read.lot(n, SECOND) for n in (1, 2, 3)]
    read.prepare(http)
    answer_pages(http, read.url, lots[:2], lots[2:], **read.query)

    result = read.call(client)

    assert all(isinstance(lot, read.model) for lot in result)
    assert [lot.raw for lot in result] == lots
    assert sent(http) == [
        LISTING_REQUEST,
        *read.first_requests,
        get(read.url, **read.query),
        get(read.url, cursor="page2"),
    ]


@pytest.mark.parametrize("read", LOT_READS)
def test_a_failed_second_page_raises_with_no_partial_list(
    client: Client, http: HttpMock, read: LotRead
):
    read.prepare(http)
    http.get(
        read.url,
        query=read.query,
        json=page(read.lot(1, SECOND), link=f"{read.url}?cursor=page2"),
    )
    http.get(f"{read.url}?cursor=page2", status=500, json={})

    with pytest.raises(RequestRefusedError):
        read.call(client)

    assert len(http.calls) == len(read.first_requests) + 3


@pytest.mark.parametrize("read", LOT_READS)
def test_an_empty_results_gives_an_empty_list(client: Client, http: HttpMock, read: LotRead):
    read.prepare(http)
    answer_pages(http, read.url, [], **read.query)

    assert read.call(client) == []


@pytest.mark.parametrize("read", LOT_READS[:2])
def test_an_unreadable_quantity_raises_naming_the_model_and_field(
    client: Client, http: HttpMock, read: LotRead
):
    lot = read.lot(1, SECOND)
    field = "quantity" if "quantity" in lot else "original_quantity"
    read.prepare(http)
    answer_pages(http, read.url, [{**lot, field: "abc"}], **read.query)

    with pytest.raises(UnreadableFieldError) as excinfo:
        read.call(client)

    assert str(excinfo.value).startswith(f"{read.model.__name__}.{field}: ")
    assert "abc" not in str(excinfo.value)


# The account number stays out of every record and message


def test_the_open_lot_read_leaks_no_account_number(client: Client, http: HttpMock):
    answer_listing(http, default_last())
    answer_positions(http, FIRST)
    answer_instrument(http)
    answer_pages(http, open_lots_url(FIRST), [open_lot(1)], **OPEN_LOT_QUERY)

    with leak_check(FIRST) as check:
        client.get_tax_lots(SYMBOL)

    assert len(check.records) >= 4


@pytest.mark.parametrize("read", ORDER_READS)
def test_the_order_lot_reads_leak_no_account_number(
    client: Client, http: HttpMock, read: OrderRead
):
    method, kind = read
    answer_listing(http, default_last())
    answer_pages(http, order_lots_url(kind), [], **order_lot_query(FIRST))

    with leak_check(FIRST) as check:
        getattr(client, method)(ORDER_ID)

    assert len(check.records) >= 2
