"""The holdings of one account, in a bounded number of requests, as models.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the whole
list of requests sent: their number, order, URLs and queries.
"""

from collections.abc import Sequence
from decimal import Decimal

import pytest

from greenrobin_stocks import Client, Holding, RequestRefusedError
from greenrobin_stocks._market_data._company.fundamentals import FUNDAMENTALS_BATCH
from greenrobin_stocks._market_data._lookups.instruments import INSTRUMENTS_BATCH
from greenrobin_stocks._market_data._lookups.quotes import QUOTES_BATCH
from tests.accounts.holdings.support import (
    ABSENT,
    ACCOUNTS,
    DIVIDENDS_READ,
    FUNDAMENTALS,
    INSTRUMENTS,
    LISTING,
    QUOTES,
    A,
    B,
    account,
    account_url,
    accounts,
    answer_account,
    answer_dividends,
    answer_fundamentals,
    answer_instruments,
    answer_listing,
    answer_market,
    answer_portfolio,
    answer_positions,
    answer_quotes,
    assert_no_error_reply,
    by_state,
    default_last,
    edited,
    fundamentals_for,
    get,
    ids_query,
    instruments,
    link,
    marked,
    market_reads,
    page,
    portfolio_read,
    positions,
    positions_reads,
    quote_for,
    sent,
    symbols_query,
    synthetic_record,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit


def three() -> list[dict[str, object]]:
    """One active, one unlisted and one inactive copied record."""
    return [by_state("active")[0], by_state("unlisted")[0], by_state("inactive")[0]]


# Under every batch limit, more positions add requests only at a page boundary


def test_38_positions_on_two_pages_send_exactly_seven_requests(client: Client, http: HttpMock):
    records = instruments()
    answer_listing(http, default_last())
    answer_account(http, A, records, split=27)

    client.build_holdings()

    expected = [
        LISTING,
        *positions_reads(A, pages=2),
        portfolio_read(A),
        *market_reads(records),
    ]
    assert sent(http) == expected
    assert len(expected) == 7
    (_, instruments_url, ids), quotes, fundamentals = (request for request in sent(http)[4:])
    assert instruments_url == INSTRUMENTS
    assert ids["ids"].split(",") == [record["id"] for record in records]
    inactive = {record["symbol"] for record in by_state("inactive")}
    for _, url, query in (quotes, fundamentals):
        symbols = query["symbols"].split(",")
        assert symbols == [
            record["symbol"] for record in records if record["symbol"] not in inactive
        ]
        assert len(symbols) == 34
        assert url in (QUOTES, FUNDAMENTALS)
    assert_no_error_reply(http)


def test_3_positions_send_the_same_kinds_one_page_fewer(client: Client, http: HttpMock):
    records = three()
    answer_listing(http, default_last())
    answer_account(http, A, records)

    client.build_holdings()

    assert sent(http) == [LISTING, *positions_reads(A), portfolio_read(A), *market_reads(records)]
    assert len(sent(http)) == 7 - 1
    assert_no_error_reply(http)


# Past a batch limit, each batch's answers reach their own holdings


def batches(values: Sequence[str], size: int) -> list[list[str]]:
    return [list(values[start : start + size]) for start in range(0, len(values), size)]


def test_holdings_past_the_batch_limits_each_get_their_own_records(client: Client, http: HttpMock):
    count = max(INSTRUMENTS_BATCH, FUNDAMENTALS_BATCH) + 1
    records = [
        edited(synthetic_record(index), simple_name=f"Synthetic {index}")
        for index in range(1, count + 1)
    ]
    by_id = {record["id"]: record for record in records}
    symbols = [record["symbol"] for record in records]
    quotes = {
        record["symbol"]: edited(quote_for(record), last_trade_price=f"{index}.000000")
        for index, record in enumerate(records, start=1)
    }
    fundamentals = {
        record["symbol"]: edited(fundamentals_for(record), pe_ratio=f"{index}.50")
        for index, record in enumerate(records, start=1)
    }
    id_batches = batches(list(by_id), INSTRUMENTS_BATCH)
    quote_batches = batches(symbols, QUOTES_BATCH)
    fundamentals_batches = batches(symbols, FUNDAMENTALS_BATCH)
    answer_listing(http, accounts())
    answer_positions(http, A, positions(records))
    answer_portfolio(http, A)
    for ids in id_batches:
        http.get(INSTRUMENTS, query=ids_query(ids), json=page([by_id[one] for one in ids]))
    for batch in quote_batches:
        http.get(QUOTES, query=symbols_query(batch), json=page([quotes[one] for one in batch]))
    for batch in fundamentals_batches:
        answer = [fundamentals[one] for one in batch]
        http.get(FUNDAMENTALS, query=symbols_query(batch), json={"results": answer})

    result = client.build_holdings()

    assert len(id_batches) == len(fundamentals_batches) == 2
    assert sent(http) == [
        LISTING,
        *positions_reads(A),
        portfolio_read(A),
        *(get(INSTRUMENTS, **ids_query(ids)) for ids in id_batches),
        *(get(QUOTES, **symbols_query(batch)) for batch in quote_batches),
        *(get(FUNDAMENTALS, **symbols_query(batch)) for batch in fundamentals_batches),
    ]
    assert list(result) == symbols
    for record in records:
        holding = result[record["symbol"]]
        assert holding.id == record["id"]
        assert holding.name == record["simple_name"]
        assert holding.price == Decimal(quotes[record["symbol"]]["last_trade_price"])
        assert holding.pe_ratio == Decimal(fundamentals[record["symbol"]]["pe_ratio"])
    assert_no_error_reply(http)


# The instruments read follows its pages


def test_a_second_instruments_page_is_read_and_its_holdings_built(client: Client, http: HttpMock):
    records = instruments()[:6]
    answer_listing(http, accounts())
    answer_positions(http, A, positions(records))
    answer_portfolio(http, A)
    answer_instruments(http, records, split=4)
    answer_quotes(http, records)
    answer_fundamentals(http, records)

    result = client.build_holdings()

    query = ids_query(record["id"] for record in records)
    assert sent(http)[3:5] == [get(INSTRUMENTS, **query), get(INSTRUMENTS, **query, cursor="page2")]
    assert list(result) == [record["symbol"] for record in records]
    assert result[records[5]["symbol"]].name == (
        records[5].get("simple_name") or records[5]["name"]
    )


def test_a_failed_instruments_page_raises_with_no_quotes_request(client: Client, http: HttpMock):
    records = instruments()[:6]
    query = ids_query(record["id"] for record in records)
    answer_listing(http, accounts())
    answer_positions(http, A, positions(records))
    answer_portfolio(http, A)
    http.get(INSTRUMENTS, query=query, json=page(records[:4], link(INSTRUMENTS, **query)))
    http.get(INSTRUMENTS, query={**query, "cursor": "page2"}, status=500, json={})

    with pytest.raises(RequestRefusedError):
        client.build_holdings()

    assert sent(http)[-1] == get(INSTRUMENTS, **query, cursor="page2")


# A given number reads that account's record, not the listing


def test_a_given_number_reads_the_account_record_once_and_no_listing(
    client: Client, http: HttpMock
):
    records = instruments()
    http.get(account_url(A), query={}, json=account(A))
    answer_account(http, A, records, split=27)

    client.build_holdings(account_number=A)

    assert sent(http) == [
        get(account_url(A)),
        *positions_reads(A, pages=2),
        portfolio_read(A),
        *market_reads(records),
    ]


@pytest.mark.parametrize("given", [False, True], ids=["default", "given"])
def test_an_account_without_a_url_has_its_holdings(client: Client, http: HttpMock, given: bool):
    records = instruments()
    first, *rest = accounts()
    without_url = edited(first, url=None)
    answer_listing(http, [*rest, without_url])
    http.get(account_url(A), query={}, json=without_url)
    answer_account(http, A, records, split=27)

    holdings = client.build_holdings(account_number=A if given else None)

    assert {held.account_number for held in holdings.values()} == {A}
    assert sent(http) == [
        get(account_url(A)) if given else LISTING,
        *positions_reads(A, pages=2),
        portfolio_read(A),
        *market_reads(records),
    ]


# A dict of models keyed by symbol, one per position


def test_the_result_is_a_dict_of_holdings_keyed_by_symbol(client: Client, http: HttpMock):
    records = instruments()
    held = positions(records)
    answer_listing(http, default_last())
    answer_account(http, A, records, split=27)

    result = client.build_holdings()

    assert isinstance(result, dict)
    assert list(result) == [record["symbol"] for record in records]
    for (symbol, one), entry in zip(result.items(), held, strict=True):
        assert isinstance(one, Holding)
        assert one.account_number == A
        assert one.symbol == symbol
        assert one.id == entry["instrument_id"]
        assert one.quantity == Decimal(entry["quantity"])
        assert one.average_buy_price == Decimal(entry["average_buy_price"])
        assert isinstance(one.quantity, Decimal)


# Name, type and P/E from the records already read


def test_name_type_and_pe_ratio_come_from_the_records_read(client: Client, http: HttpMock):
    first, second = by_state("active")[:2]
    unnamed = edited(second, simple_name=None)
    records = [first, unnamed]
    answer_listing(http, accounts())
    answer_positions(http, A, positions(records))
    answer_portfolio(http, A)
    answer_instruments(http, records)
    answer_quotes(http, records)
    answer_fundamentals(
        http,
        records,
        [
            edited(fundamentals_for(first), pe_ratio="12.50"),
            edited(fundamentals_for(second), pe_ratio=ABSENT),
        ],
    )

    result = client.build_holdings()

    named, fallback = result[first["symbol"]], result[second["symbol"]]
    assert named.name == first["simple_name"]
    assert fallback.name == second["name"]
    assert named.type == first["type"] == "stock"
    assert named.pe_ratio == Decimal("12.50")
    assert fallback.pe_ratio is None
    assert sent(http) == [LISTING, *positions_reads(A), portfolio_read(A), *market_reads(records)]


# No position, no further request


@pytest.mark.parametrize("with_dividends", [False, True])
def test_no_open_position_gives_an_empty_dict_and_nothing_after_the_positions(
    client: Client, http: HttpMock, with_dividends: bool
):
    answer_listing(http, accounts())
    answer_positions(http, A, [])

    assert client.build_holdings(with_dividends=with_dividends) == {}
    assert sent(http) == [LISTING, *positions_reads(A)]


# Nothing remembered between calls


def test_each_call_reads_the_listing_and_acts_on_its_own_default(client: Client, http: HttpMock):
    first, second = by_state("active")[:2]
    answer_listing(http, accounts())
    answer_listing(http, marked(False, True, False))
    answer_positions(http, A, positions([first], A))
    answer_positions(http, B, positions([second], B))
    answer_portfolio(http, A)
    answer_portfolio(http, B)
    answer_market(http, [first])
    answer_market(http, [second])

    one = client.build_holdings()
    other = client.build_holdings()

    assert [holding.account_number for holding in one.values()] == [A]
    assert [holding.account_number for holding in other.values()] == [B]
    assert [request for request in sent(http) if request[1] == ACCOUNTS] == [LISTING, LISTING]
    assert portfolio_read(A) in sent(http)
    assert portfolio_read(B) in sent(http)


def test_dividends_are_not_read_without_with_dividends(client: Client, http: HttpMock):
    records = three()
    answer_listing(http, accounts())
    answer_account(http, A, records)
    answer_dividends(http, [])

    client.build_holdings()

    assert DIVIDENDS_READ not in sent(http)
