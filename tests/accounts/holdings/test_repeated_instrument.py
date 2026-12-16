"""Open positions of one account naming one instrument more than once are refused.

Both holdings methods refuse them with ``UnexpectedResponseError`` once that account's
positions are read, before its portfolio or any later account is read. One instrument held in
two accounts, and two instruments sharing a symbol, still read. Every case runs on both
clients through the harness.
"""

from collections.abc import Callable

import pytest

from greenrobin_stocks import AsyncClient, Client, StockHolding, UnexpectedResponseError
from tests.accounts.holdings.support import (
    LISTING,
    POSITIONS,
    A,
    B,
    C,
    Record,
    accounts,
    answer_listing,
    answer_market,
    answer_portfolio,
    answer_positions,
    by_state,
    market_reads,
    portfolio_read,
    position,
    positions,
    positions_reads,
    sent,
)
from tests.conftest import HttpMock
from tests.docstring_raises import entries, raised
from tests.support import edited

pytestmark = pytest.mark.unit

METHODS = ("build_holdings", "build_all_holdings")


def active() -> Record:
    return by_state("active")[0]


def other_active() -> Record:
    return by_state("active")[1]


def symbol_less() -> Record:
    """An active instrument with no symbol, held by positions with none either."""
    return edited(active(), symbol=None)


def repeated(kind: str) -> tuple[Record, list[Record]]:
    """The instrument and ``A``'s open positions repeating it, by ``kind``."""
    if kind == "pair":
        return active(), [position(active()) for _ in range(2)]
    if kind == "three":
        return active(), [position(active()) for _ in range(3)]
    if kind == "symbol-less pair":
        record = symbol_less()
        return record, [position(record, symbol=None) for _ in range(2)]
    if kind == "two tickers":
        return active(), [position(active()), position(active(), symbol="OLD")]
    record = active()
    return record, [position(record), position(record, instrument_id=record["id"].upper())]


REPEATS = ("pair", "three", "symbol-less pair", "two tickers", "two letter cases")


def answer_everything(http: HttpMock, held: dict[str, list[Record]], records: list[Record]) -> None:
    """Register every read both methods would send were nothing refused.

    ``held`` maps each account to its open positions; an account with some has a portfolio.
    """
    answer_listing(http, accounts())
    for number in (A, B, C):
        answer_positions(http, number, held.get(number, []))
        if held.get(number):
            answer_portfolio(http, number)
    answer_market(http, records)


def build(client: Client, name: str) -> object:
    return getattr(client, name)()


# The refusal


@pytest.mark.parametrize("kind", REPEATS)
@pytest.mark.parametrize("name", METHODS)
def test_an_account_s_positions_repeating_an_instrument_raise_before_its_portfolio(
    client: Client, http: HttpMock, name: str, kind: str
):
    record, held = repeated(kind)
    answer_everything(http, {A: held}, [record])

    with pytest.raises(UnexpectedResponseError) as caught:
        build(client, name)

    error = caught.value
    assert error.status is None
    assert error.method == "GET"
    assert error.url == POSITIONS
    assert error.body == held
    assert sent(http) == [LISTING, *positions_reads(A)]
    for value in (A, record["id"], record["id"].upper(), record["symbol"]):
        assert value is None or value not in str(error), value


def test_a_later_account_s_repeat_stops_every_read_after_its_positions(
    client: Client, http: HttpMock
):
    record, other = active(), other_active()
    answer_everything(
        http, {A: [position(other, A)], B: positions([record, record], B)}, [other, record]
    )

    with pytest.raises(UnexpectedResponseError) as caught:
        client.build_all_holdings()

    assert caught.value.body == positions([record, record], B)
    assert sent(http) == [LISTING, *positions_reads(A), *positions_reads(B)]


def test_only_the_positions_sharing_the_instrument_are_the_body(client: Client, http: HttpMock):
    record, other = active(), other_active()
    held = [position(record), position(other), position(record)]
    answer_everything(http, {A: held}, [record, other])

    with pytest.raises(UnexpectedResponseError) as caught:
        client.build_holdings()

    assert caught.value.body == [held[0], held[2]]


# What still reads


def test_one_instrument_in_two_accounts_is_read_for_both(client: Client, http: HttpMock):
    record = active()
    answer_everything(http, {A: [position(record, A)], B: [position(record, B)]}, [record])

    holdings = client.build_all_holdings()

    assert [(one.account_number, one.id) for one in holdings] == [
        (A, record["id"]),
        (B, record["id"]),
    ]
    assert sent(http) == [
        LISTING,
        *positions_reads(A),
        *positions_reads(B),
        *positions_reads(C),
        portfolio_read(A),
        portfolio_read(B),
        *market_reads([record, record]),
    ]


def test_instruments_sharing_a_symbol_read_keyed_as_before(client: Client, http: HttpMock):
    record = active()
    older = edited(by_state("unlisted")[0], symbol=record["symbol"])
    answer_everything(http, {A: positions([record, older])}, [record, older])

    keyed = client.build_holdings()

    assert {key: holding.id for key, holding in keyed.items()} == {
        record["symbol"]: record["id"],
        older["id"]: older["id"],
    }


def test_instruments_sharing_a_symbol_each_give_a_holding_of_every_account(
    client: Client, http: HttpMock
):
    record = active()
    older = edited(by_state("unlisted")[0], symbol=record["symbol"])
    answer_everything(http, {A: positions([record, older])}, [record, older])

    holdings: list[StockHolding] = client.build_all_holdings()

    assert [one.id for one in holdings] == [record["id"], older["id"]]


# The docstrings


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", METHODS)
def test_each_method_s_raises_names_the_repeated_instrument_as_an_unexpected_answer(
    cls: type, name: str
):
    method: Callable[..., object] = getattr(cls, name)

    assert UnexpectedResponseError in raised(method)
    assert "instrument" in entries(method)["UnexpectedResponseError"]
