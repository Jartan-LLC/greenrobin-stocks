"""Inactive, unlisted and symbol-less instruments, and the absorbed markers.

An inactive instrument is kept without market values and asked for no quote or
fundamentals; an unknown quote or fundamentals entry, or a quote with no trade price,
leaves only that holding without the values it gives. Every case runs on both clients.
"""

from collections.abc import Iterable, Mapping
from decimal import Decimal

import pytest

from greenrobin_stocks import Client, Holding, UnreadableFieldError
from tests.accounts.holdings.support import (
    FUNDAMENTALS,
    QUOTES,
    A,
    B,
    C,
    Record,
    accounts,
    answer_fundamentals,
    answer_instruments,
    answer_listing,
    answer_market,
    answer_portfolio,
    answer_positions,
    answer_quotes,
    by_state,
    fundamentals_for,
    inactive_400,
    page,
    portfolio,
    position,
    positions,
    quote_for,
    sent,
    symbols_of,
    symbols_query,
    synthetic_record,
)
from tests.conftest import HttpMock
from tests.support import REMOVED, edited

pytestmark = pytest.mark.unit

MARKET_VALUES = (
    "price",
    "equity",
    "equity_change",
    "percent_change",
    "intraday_percent_change",
    "percentage",
)
INACTIVE_ABSENT = (*MARKET_VALUES, "pe_ratio", "name", "type")


def answer_one(  # noqa: PLR0913 -- the mock and records, then the answers a case varies
    http: HttpMock,
    records: list[Record],
    *,
    held: list[Record] | None = None,
    null_inactive: bool = True,
    quotes: list[Record | None] | None = None,
    fundamentals: list[Record | None] | None = None,
) -> None:
    """``A``'s positions over ``records``, its portfolio with equity to measure against."""
    answer_listing(http, accounts())
    answer_positions(http, A, positions(records) if held is None else held)
    answer_portfolio(http, A, portfolio(A, equity="1000.00", extended_hours_equity=None))
    answer_instruments(http, records, null_inactive=null_inactive)
    if any(record["state"] != "inactive" for record in records):
        answer_quotes(http, records, quotes)
        answer_fundamentals(http, records, fundamentals)


def symbols_asked(http: HttpMock, url: str) -> list[str]:
    [query] = [query for _, sent_url, query in sent(http) if sent_url == url]
    return query["symbols"].split(",")


def assert_inactive(holding: Holding, entry: Record, number: str = A) -> None:
    assert holding.instrument_state == "inactive"
    assert holding.id == entry["instrument_id"]
    assert holding.account_number == number
    assert holding.quantity == Decimal(entry["quantity"])
    assert holding.average_buy_price == Decimal(entry["average_buy_price"])
    for name in (*MARKET_VALUES, "pe_ratio"):
        assert getattr(holding, name) is None, name


def assert_priced(holding: Holding) -> None:
    for name in MARKET_VALUES:
        if name != "intraday_percent_change":
            assert getattr(holding, name) is not None, name
    # The captured position bought no shares today: its intraday_average_buy_price is 0.
    assert holding.intraday_percent_change is None


# A null instruments item is an inactive holding, kept


def test_a_null_instruments_item_is_kept_without_market_values(client: Client, http: HttpMock):
    active, inactive = by_state("active")[0], by_state("inactive")[0]
    held = positions([active, inactive])
    answer_one(http, [active, inactive], held=held)

    result = client.build_holdings()

    assert list(result) == [active["symbol"], inactive["symbol"]]
    holding = result[inactive["symbol"]]
    assert_inactive(holding, held[1])
    assert holding.name is None
    assert holding.type is None
    assert_priced(result[active["symbol"]])
    for url in (QUOTES, FUNDAMENTALS):
        assert symbols_asked(http, url) == [active["symbol"]]


# An inactive record is inactive too, named from its record


def test_an_inactive_record_is_asked_for_nothing_and_named_from_its_record(
    client: Client, http: HttpMock
):
    active, inactive = by_state("active")[0], by_state("inactive")[0]
    held = positions([active, inactive])
    answer_one(http, [active, inactive], held=held, null_inactive=False)

    holding = client.build_holdings()[inactive["symbol"]]

    assert_inactive(holding, held[1])
    assert holding.name == (inactive.get("simple_name") or inactive["name"])
    assert holding.type == inactive["type"]
    for url in (QUOTES, FUNDAMENTALS):
        assert inactive["symbol"] not in symbols_asked(http, url)


# An unlisted instrument is priced like an active one


def test_an_unlisted_instrument_is_asked_for_and_priced(client: Client, http: HttpMock):
    unlisted = by_state("unlisted")[0]
    answer_one(http, [unlisted])

    holding = client.build_holdings()[unlisted["symbol"]]

    assert holding.instrument_state == "unlisted"
    assert_priced(holding)
    for url in (QUOTES, FUNDAMENTALS):
        assert symbols_asked(http, url) == [unlisted["symbol"]]


# All inactive, no quotes or fundamentals request


@pytest.mark.parametrize("null_inactive", [True, False])
def test_all_inactive_sends_no_quotes_or_fundamentals_request(
    client: Client, http: HttpMock, null_inactive: bool
):
    records = by_state("inactive")
    held = positions(records)
    answer_one(http, records, held=held, null_inactive=null_inactive)

    result = client.build_holdings()

    assert [url for _, url, _ in sent(http)][-1] == "https://api.robinhood.com/instruments/"
    assert list(result) == [record["symbol"] for record in records]
    for holding, entry in zip(result.values(), held, strict=True):
        assert_inactive(holding, entry)


# A holding with no symbol is keyed by its instrument id and kept


def test_a_symbol_less_holding_is_keyed_by_its_instrument_id(client: Client, http: HttpMock):
    active, nameless, delisted = (
        by_state("active")[0],
        edited(by_state("active")[1], symbol=None),
        by_state("inactive")[0],
    )
    held = [
        position(active),
        position(nameless, symbol=REMOVED),
        position(delisted, symbol=None),
    ]
    answer_one(http, [active, nameless, delisted], held=held)

    result = client.build_holdings()

    assert list(result) == [active["symbol"], nameless["id"], delisted["id"]]
    assert result[nameless["id"]].symbol is None
    assert result[nameless["id"]].instrument_state == "active"
    assert result[nameless["id"]].price is None
    assert result[delisted["id"]].instrument_state == "inactive"
    for url in (QUOTES, FUNDAMENTALS):
        assert symbols_asked(http, url) == [active["symbol"]]


def test_a_holding_s_id_is_its_key_lower_cased(client: Client, http: HttpMock):
    active, nameless = by_state("active")[0], edited(by_state("active")[1], symbol=None)
    held = [
        position(active),
        position(nameless, symbol=REMOVED, instrument_id=nameless["id"].upper()),
    ]
    answer_one(http, [active, nameless], held=held)

    result = client.build_holdings()

    assert result[nameless["id"]].id == nameless["id"]


# A symbol blank once trimmed, or holding a comma, is read as no symbol

UNUSABLE = pytest.mark.parametrize(
    "unusable",
    [" ", "\t \n", "BRK,A", " , "],
    ids=["space", "whitespace", "comma", "lone-comma"],
)


def without_symbol(no_symbol: object, number: str = A) -> tuple[list[Record], list[Record]]:
    """Records and positions where three of four tickers are ``no_symbol``.

    ``REMOVED`` removes the position's ticker and sets the record's to ``None``. The
    second instrument lacks its ticker in its position and its record, the third only in
    its position, and the fourth, delisted, in its position.
    """
    record_symbol = None if no_symbol is REMOVED else no_symbol
    active, nameless, fallback = by_state("active")[:3]
    delisted = by_state("inactive")[0]
    edited(nameless, symbol=record_symbol)
    records = [active, nameless, fallback, delisted]
    held = [
        position(active, number),
        position(nameless, number, symbol=no_symbol),
        position(fallback, number, symbol=no_symbol),
        position(delisted, number, symbol=no_symbol),
    ]
    return records, held


def raws(holdings: Iterable[Holding]) -> list[Mapping[str, object]]:
    return [holding.raw for holding in holdings]


@UNUSABLE
def test_an_unusable_symbol_is_keyed_and_asked_as_no_symbol(
    client: Client, http: HttpMock, unusable: str
):
    records, held = without_symbol(unusable)
    answer_one(http, records, held=held)
    unusable_result = client.build_holdings()
    records, held = without_symbol(REMOVED)
    answer_one(http, records, held=held)
    absent_result = client.build_holdings()

    active, nameless, fallback, delisted = records
    assert list(unusable_result) == [
        active["symbol"],
        nameless["id"],
        fallback["symbol"],
        delisted["id"],
    ]
    assert list(unusable_result) == list(absent_result)
    assert raws(unusable_result.values()) == raws(absent_result.values())
    assert unusable_result[active["symbol"]].price is not None
    for url in (QUOTES, FUNDAMENTALS):
        [unusable_query, absent_query] = [
            query["symbols"] for _, sent_url, query in sent(http) if sent_url == url
        ]
        assert unusable_query == absent_query == f"{active['symbol']},{fallback['symbol']}"


@UNUSABLE
def test_an_unusable_symbol_in_b_is_read_as_no_symbol_under_build_all_holdings(
    client: Client, http: HttpMock, unusable: str
):
    in_a = by_state("active")[3]

    def answer(no_symbol: object) -> None:
        records, held = without_symbol(no_symbol, B)
        answer_listing(http, accounts())
        answer_positions(http, A, positions([in_a], A))
        answer_positions(http, B, held)
        answer_positions(http, C, [])
        answer_portfolio(http, A)
        answer_portfolio(http, B)
        answer_market(http, [in_a, *records])

    answer(unusable)
    unusable_result = client.build_all_holdings()
    answer(REMOVED)
    absent_result = client.build_all_holdings()

    assert [holding.account_number for holding in unusable_result] == [A, B, B, B, B]
    assert [holding.symbol is None for holding in unusable_result] == [
        False,
        False,
        True,
        False,
        True,
    ]
    assert raws(unusable_result) == raws(absent_result)
    assert unusable_result[0].price is not None
    for url in (QUOTES, FUNDAMENTALS):
        [unusable_query, absent_query] = [
            query["symbols"] for _, sent_url, query in sent(http) if sent_url == url
        ]
        assert unusable_query == absent_query


# Two positions sharing a symbol both keep a holding


def test_a_holding_whose_symbol_an_earlier_one_has_is_keyed_by_its_instrument_id(
    client: Client, http: HttpMock
):
    active = by_state("active")[0]
    delisted = edited(by_state("inactive")[0], symbol=active["symbol"])
    answer_one(http, [active, delisted])

    result = client.build_holdings()

    assert list(result) == [active["symbol"], delisted["id"]]
    assert result[active["symbol"]].instrument_state == "active"
    assert result[delisted["id"]].symbol == active["symbol"]
    assert result[delisted["id"]].instrument_state == "inactive"


# A quote or fundamentals record of another instrument is never a holding's


def test_a_quote_naming_another_instrument_leaves_the_holding_unpriced(
    client: Client, http: HttpMock
):
    unlisted = by_state("unlisted")[0]
    # Another stock took the ticker: its quote answers the holding's symbol.
    taker = edited(synthetic_record(1), symbol=unlisted["symbol"])
    answer_one(http, [unlisted], quotes=[quote_for(taker)])

    holding = client.build_holdings()[unlisted["symbol"]]

    assert holding.instrument_state == "unlisted"
    assert holding.quantity is not None
    for name in (*MARKET_VALUES, "pe_ratio"):
        assert getattr(holding, name) is None, name
    assert FUNDAMENTALS not in [url for _, url, _ in sent(http)]


@pytest.mark.parametrize("older_first", [True, False], ids=["older-first", "older-second"])
def test_holdings_sharing_a_ticker_take_only_their_own_instrument_s_values(
    client: Client, http: HttpMock, older_first: bool
):
    active = by_state("active")[0]
    older = edited(by_state("unlisted")[0], symbol=active["symbol"])
    records = [older, active] if older_first else [active, older]
    priced = edited(fundamentals_for(active), pe_ratio="8.25")
    answer_one(http, records, quotes=[quote_for(active)], fundamentals=[priced])

    by_id = {holding.id: holding for holding in client.build_holdings().values()}

    assert_priced(by_id[active["id"]])
    assert by_id[active["id"]].pe_ratio == Decimal("8.25")
    assert by_id[older["id"]].instrument_state == "unlisted"
    for name in (*MARKET_VALUES, "pe_ratio"):
        assert getattr(by_id[older["id"]], name) is None, name
    assert symbols_asked(http, FUNDAMENTALS) == [active["symbol"]]


def test_positions_in_one_instrument_keyed_alike_raise(client: Client, http: HttpMock):
    active = by_state("active")[0]
    # The second takes the instrument id as its key, which leaves the third none.
    answer_one(http, [active], held=[position(active) for _ in range(3)])

    with pytest.raises(UnreadableFieldError, match=r"^StockPosition\.instrument_id: "):
        client.build_holdings()


# One instrument under two tickers is asked its fundamentals once


def answer_two_tickers(http: HttpMock, active: Record) -> Record:
    """Quote ``active`` under its own symbol and ``OLD``; answer its fundamentals once.

    Returns the fundamentals record, asked under ``active``'s symbol alone.
    """
    answer_instruments(http, [active])
    quote = quote_for(active)
    http.get(
        QUOTES,
        query=symbols_query([active["symbol"], "OLD"]),
        json=page([quote, edited(dict(quote), symbol="OLD")]),
    )
    record = edited(fundamentals_for(active), pe_ratio="8.25")
    http.get(FUNDAMENTALS, query=symbols_query([active["symbol"]]), json={"results": [record]})
    return record


def test_one_instrument_under_two_tickers_in_one_account_is_asked_once(
    client: Client, http: HttpMock
):
    active = by_state("active")[0]
    answer_listing(http, accounts())
    answer_positions(http, A, [position(active), position(active, symbol="OLD")])
    answer_portfolio(http, A, portfolio(A, equity="1000.00", extended_hours_equity=None))
    answer_two_tickers(http, active)

    result = client.build_holdings()

    assert list(result) == [active["symbol"], "OLD"]
    assert [holding.pe_ratio for holding in result.values()] == [Decimal("8.25")] * 2
    assert symbols_asked(http, FUNDAMENTALS) == [active["symbol"]]


def test_one_instrument_under_two_tickers_across_accounts_is_asked_once(
    client: Client, http: HttpMock
):
    active = by_state("active")[0]
    answer_listing(http, accounts())
    answer_positions(http, A, [position(active, A)])
    answer_positions(http, B, [position(active, B, symbol="OLD")])
    answer_positions(http, C, [])
    answer_portfolio(http, A)
    answer_portfolio(http, B)
    answer_two_tickers(http, active)

    result = client.build_all_holdings()

    assert [(holding.account_number, holding.symbol) for holding in result] == [
        (A, active["symbol"]),
        (B, "OLD"),
    ]
    assert [holding.pe_ratio for holding in result] == [Decimal("8.25")] * 2
    assert symbols_asked(http, FUNDAMENTALS) == [active["symbol"]]


def test_a_second_ticker_whose_quote_names_another_instrument_has_no_pe_ratio(
    client: Client, http: HttpMock
):
    active = by_state("active")[0]
    # Another stock took the ticker the second position still reports.
    taker = edited(synthetic_record(1), symbol="NEW")
    answer_listing(http, accounts())
    answer_positions(http, A, [position(active), position(active, symbol="NEW")])
    answer_portfolio(http, A, portfolio(A, equity="1000.00", extended_hours_equity=None))
    answer_instruments(http, [active])
    http.get(
        QUOTES,
        query=symbols_query([active["symbol"], "NEW"]),
        json=page([quote_for(active), quote_for(taker)]),
    )
    record = edited(fundamentals_for(active), pe_ratio="8.25")
    http.get(FUNDAMENTALS, query=symbols_query([active["symbol"]]), json={"results": [record]})

    result = client.build_holdings()

    assert result[active["symbol"]].pe_ratio == Decimal("8.25")
    assert result["NEW"].price is None
    assert result["NEW"].pe_ratio is None


# An unknown symbol in quotes or fundamentals is absorbed on that holding only


def test_an_unknown_quote_leaves_that_holding_without_market_values(client: Client, http: HttpMock):
    first, second = by_state("active")[:2]
    answer_one(http, [first, second], quotes=[None, quote_for(second)])

    result = client.build_holdings()

    unknown, known = result[first["symbol"]], result[second["symbol"]]
    for name in MARKET_VALUES:
        assert getattr(unknown, name) is None, name
    assert unknown.quantity is not None
    assert_priced(known)


def test_unknown_fundamentals_leave_that_holding_without_pe_ratio_only(
    client: Client, http: HttpMock
):
    first, second = by_state("active")[:2]
    priced = edited(fundamentals_for(second), pe_ratio="8.25")
    answer_one(http, [first, second], fundamentals=[None, priced])

    result = client.build_holdings()

    unknown, known = result[first["symbol"]], result[second["symbol"]]
    assert unknown.pe_ratio is None
    assert_priced(unknown)
    assert known.pe_ratio == Decimal("8.25")


def test_the_inactive_instruments_400_on_quotes_is_absorbed_as_unknown(
    client: Client, http: HttpMock
):
    first, second = by_state("active")[:2]
    answer_listing(http, accounts())
    answer_positions(http, A, positions([first, second]))
    answer_portfolio(http, A, portfolio(A, equity="1000.00", extended_hours_equity=None))
    answer_instruments(http, [first, second])
    http.get(
        QUOTES, query=symbols_query(symbols_of([first, second])), status=400, json=inactive_400()
    )
    answer_fundamentals(http, [first, second])

    result = client.build_holdings()

    for holding in result.values():
        for name in MARKET_VALUES:
            assert getattr(holding, name) is None, name
        assert holding.quantity is not None
    assert [url for _, url, _ in sent(http)][-1] == FUNDAMENTALS


# A quote with no trade price is absorbed; otherwise the latest-price rule picks


def test_a_quote_without_a_trade_price_leaves_that_holding_unpriced(client: Client, http: HttpMock):
    first, second = by_state("active")[:2]
    unpriced = edited(
        quote_for(first),
        last_trade_price=None,
        last_extended_hours_trade_price=None,
        last_non_reg_trade_price=None,
    )
    overnight = edited(
        quote_for(second),
        last_trade_price="1.00",
        venue_last_trade_time="2026-01-02T21:00:00Z",
        last_extended_hours_trade_price="2.00",
        last_non_reg_trade_price="3.00",
        venue_last_non_reg_trade_time="2026-01-03T01:00:00Z",
    )
    answer_one(http, [first, second], quotes=[unpriced, overnight])

    result = client.build_holdings()

    for name in MARKET_VALUES:
        assert getattr(result[first["symbol"]], name) is None, name
    assert result[second["symbol"]].price == Decimal("3.00")


def test_without_an_overnight_trade_the_extended_hours_trade_is_the_price(
    client: Client, http: HttpMock
):
    record = by_state("active")[0]
    quote = edited(
        quote_for(record),
        last_trade_price="1.00",
        last_extended_hours_trade_price="2.00",
        last_non_reg_trade_price=None,
    )
    answer_one(http, [record], quotes=[quote])

    assert client.build_holdings()[record["symbol"]].price == Decimal("2.00")


# An inactive instrument held in B, across every account


def test_an_inactive_holding_of_b_is_kept_under_build_all_holdings(client: Client, http: HttpMock):
    active, inactive = by_state("active")[0], by_state("inactive")[0]
    held = position(inactive, B)
    answer_listing(http, accounts())
    answer_positions(http, A, positions([active], A))
    answer_positions(http, B, [held])
    answer_positions(http, "700000003", [])
    answer_portfolio(http, A)
    answer_portfolio(http, B)
    answer_instruments(http, [active, inactive])
    answer_quotes(http, [active])
    answer_fundamentals(http, [active])

    result = client.build_all_holdings()

    assert [holding.account_number for holding in result] == [A, B]
    assert_inactive(result[1], held, B)
    for url in (QUOTES, FUNDAMENTALS):
        assert inactive["symbol"] not in symbols_asked(http, url)
