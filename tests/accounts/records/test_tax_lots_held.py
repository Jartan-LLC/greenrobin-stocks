"""``get_tax_lots`` resolves the symbol through each asked account's open positions first.

Robinhood's symbol search leaves out a delisted stock's instrument, though an account still
holding the stock names that instrument in its position. Every case runs on ``Client`` and
``AsyncClient`` through the harness and asserts the exact requests sent, in order.
"""

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from tests.accounts.records.lot_support import (
    INSTRUMENT_ID,
    INSTRUMENT_REQUEST,
    OPEN_LOT_QUERY,
    SYMBOL,
    answer_instrument,
    answer_positions,
    held_position,
    open_lot,
    open_lots_request,
    open_lots_url,
    positions_request,
)
from tests.accounts.records.support import (
    FIRST,
    LISTING_REQUEST,
    SECOND,
    accounts,
    answer_listing,
    answer_pages,
    sent,
)
from tests.conftest import HttpMock
from tests.docstring_raises import raised
from tests.support import ANSWER_CLAUSE, REMOVED, edited

pytestmark = pytest.mark.unit

# The held stock's delisted instrument, which the symbol search doesn't return.
HELD_ID = "5d6e7f80-91a2-4b3c-8d4e-5f6a7b8c9d0e"
# Another stock's instrument, held under another symbol.
OTHER_ID = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d"
OTHER_SYMBOL = "WXYZ"
AMBIGUOUS = (
    "unexpected answer: GET https://api.robinhood.com/positions/: two positions of one account "
    "hold the symbol with different instruments"
)
NOT_ASKED = (
    "unexpected answer: GET https://api.robinhood.com/positions/: a position is of an account "
    "not asked for, or names none"
)


def answer_lots(http: HttpMock, number: str, instrument_id: str, *ns: int) -> None:
    answer_pages(
        http,
        open_lots_url(number, instrument_id),
        [open_lot(n, number) for n in ns],
        **OPEN_LOT_QUERY,
    )


def test_a_held_unlisted_stocks_lots_read_through_its_position_with_no_lookup(
    client: Client, http: HttpMock
):
    # GIVEN the default account holding "abcd", whose instrument the symbol search doesn't find
    answer_listing(http, accounts())
    answer_positions(http, FIRST, held_position(FIRST, symbol="abcd", instrument_id=HELD_ID))
    answer_instrument(http, known=False)
    answer_lots(http, FIRST, HELD_ID, 1, 2)

    result = client.get_tax_lots(SYMBOL)

    assert [lot.raw for lot in result] == [open_lot(1), open_lot(2)]
    assert sent(http) == [
        LISTING_REQUEST,
        positions_request(FIRST),
        open_lots_request(FIRST, HELD_ID),
    ]
    assert INSTRUMENT_REQUEST not in sent(http)


def test_positions_naming_one_instrument_in_two_letter_cases_read_its_lots_once(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())
    answer_positions(
        http,
        FIRST,
        held_position(FIRST, symbol="ABCD", instrument_id=HELD_ID.upper()),
        held_position(FIRST, symbol="abcd", instrument_id=HELD_ID),
    )
    answer_lots(http, FIRST, HELD_ID, 1)

    result = client.get_tax_lots(SYMBOL)

    assert [lot.raw for lot in result] == [open_lot(1)]
    assert sent(http) == [
        LISTING_REQUEST,
        positions_request(FIRST),
        open_lots_request(FIRST, HELD_ID),
    ]


@pytest.mark.parametrize(
    "position",
    [
        pytest.param({}, id="none-held"),
        pytest.param({"symbol": OTHER_SYMBOL, "instrument_id": OTHER_ID}, id="another-stock-held"),
        pytest.param({"instrument_id": None}, id="null-instrument-id"),
        pytest.param({"instrument_id": REMOVED}, id="absent-instrument-id"),
        pytest.param({"symbol": None}, id="null-symbol"),
    ],
)
def test_with_no_matching_position_the_lookup_resolves_the_lots(
    client: Client, http: HttpMock, position: dict[str, object]
):
    held = [] if not position else [edited(held_position(FIRST), **position)]
    answer_listing(http, accounts())
    answer_positions(http, FIRST, *held)
    answer_instrument(http)
    answer_lots(http, FIRST, INSTRUMENT_ID, 1)

    result = client.get_tax_lots(SYMBOL)

    assert [lot.raw for lot in result] == [open_lot(1)]
    assert sent(http) == [
        LISTING_REQUEST,
        positions_request(FIRST),
        INSTRUMENT_REQUEST,
        open_lots_request(FIRST),
    ]


def test_a_symbol_neither_held_nor_known_raises_with_no_lot_read(client: Client, http: HttpMock):
    answer_listing(http, accounts())
    answer_positions(http, FIRST, held_position(FIRST, symbol=OTHER_SYMBOL, instrument_id=OTHER_ID))
    answer_instrument(http, known=False)

    with pytest.raises(UnknownSymbolError) as raised_error:
        client.get_tax_lots(SYMBOL)

    assert raised_error.value.symbol == SYMBOL
    assert sent(http) == [LISTING_REQUEST, positions_request(FIRST), INSTRUMENT_REQUEST]


def test_two_matching_positions_with_different_instruments_raise_before_the_lookup(
    client: Client, http: HttpMock
):
    held = [
        held_position(FIRST, symbol="ABCD", instrument_id=HELD_ID),
        held_position(FIRST, symbol="abcd", instrument_id=OTHER_ID),
    ]
    answer_listing(http, accounts())
    answer_positions(http, FIRST, *held)
    answer_instrument(http)

    with pytest.raises(UnexpectedResponseError) as raised_error:
        client.get_tax_lots(SYMBOL, account_number=[FIRST, SECOND])

    assert str(raised_error.value) == f"{AMBIGUOUS}; {ANSWER_CLAUSE}"
    assert raised_error.value.status is None
    assert raised_error.value.body == held
    assert sent(http) == [LISTING_REQUEST, positions_request(FIRST)]


def test_an_account_holding_it_reads_its_lots_when_another_account_has_none_and_lookup_fails(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())
    answer_positions(http, FIRST, held_position(FIRST, instrument_id=HELD_ID))
    answer_positions(
        http, SECOND, held_position(SECOND, symbol=OTHER_SYMBOL, instrument_id=OTHER_ID)
    )
    answer_instrument(http, known=False)
    answer_lots(http, FIRST, HELD_ID, 1)

    result = client.get_tax_lots(SYMBOL, account_number=[FIRST, SECOND])

    assert [lot.raw for lot in result] == [open_lot(1)]
    assert sent(http) == [
        LISTING_REQUEST,
        positions_request(FIRST),
        positions_request(SECOND),
        INSTRUMENT_REQUEST,
        open_lots_request(FIRST, HELD_ID),
    ]


def test_each_account_reads_its_lots_of_its_own_instrument_in_the_order_asked(
    client: Client, http: HttpMock
):
    # GIVEN SECOND holding the delisted stock and FIRST not holding it, the lookup finding another
    answer_listing(http, accounts())
    answer_positions(http, SECOND, held_position(SECOND, instrument_id=HELD_ID))
    answer_positions(http, FIRST)
    answer_instrument(http)
    answer_lots(http, SECOND, HELD_ID, 1)
    answer_lots(http, FIRST, INSTRUMENT_ID, 2)

    result = client.get_tax_lots(SYMBOL, account_number=[SECOND, FIRST])

    assert [lot.raw for lot in result] == [open_lot(1, SECOND), open_lot(2, FIRST)]
    assert sent(http) == [
        LISTING_REQUEST,
        positions_request(SECOND),
        positions_request(FIRST),
        INSTRUMENT_REQUEST,
        open_lots_request(SECOND, HELD_ID),
        open_lots_request(FIRST),
    ]


def test_a_position_of_another_account_raises_before_the_lookup(client: Client, http: HttpMock):
    stray = held_position(SECOND, instrument_id=HELD_ID)
    answer_listing(http, accounts())
    answer_positions(http, FIRST, stray)
    answer_instrument(http)

    with pytest.raises(UnexpectedResponseError) as raised_error:
        client.get_tax_lots(SYMBOL)

    assert str(raised_error.value) == f"{NOT_ASKED}; {ANSWER_CLAUSE}"
    assert raised_error.value.body == stray
    assert sent(http) == [LISTING_REQUEST, positions_request(FIRST)]


def test_a_position_holding_an_unreadable_value_raises_before_the_lookup(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())
    answer_positions(http, FIRST, edited(held_position(FIRST), quantity="not a number"))
    answer_instrument(http)

    with pytest.raises(UnreadableFieldError, match=r"^StockPosition\.quantity: "):
        client.get_tax_lots(SYMBOL)

    assert sent(http) == [LISTING_REQUEST, positions_request(FIRST)]


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_get_tax_lots_names_the_position_and_lookup_failures(cls: type[Client | AsyncClient]):
    names = raised(cls.get_tax_lots)

    assert {UnknownSymbolError, UnexpectedResponseError, UnreadableFieldError} <= names
