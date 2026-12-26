"""The per-account record read the positions, the open tax lots and the dividends share.

Each case runs ``get_all_positions``, ``get_tax_lots`` and ``get_dividends`` on ``Client`` and
``AsyncClient`` through the harness and asserts the exact requests sent. A read checks every
record is of the account it was sent for, at its own place: a dividend's account before the
dividend is built, a position's and a lot's after. A refusal stops the call with no list.
"""

import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType
from typing import Any

import pytest

from greenrobin_stocks import Client, UnexpectedResponseError, UnreadableFieldError
from greenrobin_stocks._accounts._records import account_reads, dividends, positions, tax_lots
from tests.accounts.records.lot_support import (
    INSTRUMENT_REQUEST,
    OPEN_LOT_QUERY,
    SYMBOL,
    answer_instrument,
    answer_positions,
    open_lot,
    open_lots_url,
    positions_request,
)
from tests.accounts.records.support import (
    DIVIDENDS,
    FIRST,
    LISTING_REQUEST,
    POSITIONS,
    SECOND,
    THIRD,
    Request,
    account_url,
    accounts,
    answer_listing,
    answer_pages,
    dividends as dividend_entries,
    get,
    positions as position_entries,
    renumbered,
    sent,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE, edited

pytestmark = pytest.mark.unit

Entry = dict[str, Any]
UNREADABLE = "not a number"


@dataclass(frozen=True)
class Read:
    """One public read over the per-account read, and how its answers are made."""

    call: Callable[[Client, list[str]], list[Any]]
    url: Callable[[str], str]
    query: Callable[[str], dict[str, str]]
    records: Callable[[str], list[Entry]]
    of: Callable[[Entry, str], Entry]
    # Requests between the listing and the first account's read, for the accounts asked.
    before: Callable[[list[str]], list[Request]]
    answer_before: Callable[[HttpMock, list[str]], None]
    # A number field of the record's model.
    number_field: str
    # The error a record of another account holding an unreadable value raises.
    foreign_unreadable: type[Exception]

    def answer(self, http: HttpMock, number: str, *pages: list[Entry]) -> None:
        answer_pages(http, self.url(number), *pages, **self.query(number))

    def request(self, number: str) -> Request:
        return get(self.url(number), **self.query(number))


def _no_requests(_: list[str]) -> list[Request]:
    return []


def _no_answers(_: HttpMock, __: list[str]) -> None:
    return None


def _lot_requests(asked: list[str]) -> list[Request]:
    # Each asked account's open positions, then the lookup none of them answers.
    return [*map(positions_request, asked), INSTRUMENT_REQUEST]


def _answer_lot_requests(http: HttpMock, asked: list[str]) -> None:
    for number in asked:
        answer_positions(http, number)
    answer_instrument(http)


POSITIONS_READ = Read(
    call=lambda client, numbers: client.get_all_positions(account_number=numbers),
    url=lambda _: POSITIONS,
    query=lambda number: {"account_number": number},
    records=lambda number: renumbered(position_entries(), number),
    of=lambda entry, number: edited(entry, account_number=number),
    before=_no_requests,
    answer_before=_no_answers,
    number_field="quantity",
    foreign_unreadable=UnreadableFieldError,
)
LOTS_READ = Read(
    call=lambda client, numbers: client.get_tax_lots(SYMBOL, account_number=numbers),
    url=open_lots_url,
    query=lambda _: OPEN_LOT_QUERY,
    records=lambda number: [open_lot(n, number) for n in (1, 2, 3)],
    of=lambda entry, number: edited(entry, account_number=number),
    before=_lot_requests,
    answer_before=_answer_lot_requests,
    number_field="quantity",
    foreign_unreadable=UnreadableFieldError,
)
DIVIDENDS_READ = Read(
    call=lambda client, numbers: client.get_dividends(account_number=numbers),
    url=lambda _: DIVIDENDS,
    query=lambda number: {"account_numbers": number},
    records=lambda number: [
        edited(entry, account=account_url(number)) for entry in dividend_entries()
    ],
    of=lambda entry, number: edited(entry, account=account_url(number)),
    before=_no_requests,
    answer_before=_no_answers,
    number_field="amount",
    foreign_unreadable=UnexpectedResponseError,
)
READS = [
    pytest.param(POSITIONS_READ, id="positions"),
    pytest.param(LOTS_READ, id="open-lots"),
    pytest.param(DIVIDENDS_READ, id="dividends"),
]


def raws(result: list[Any]) -> list[Entry]:
    return [dict(record.raw) for record in result]


@pytest.mark.parametrize("read", READS)
def test_each_asked_account_is_read_in_the_order_asked_every_page_and_its_records_kept_in_order(
    client: Client, http: HttpMock, read: Read
):
    # GIVEN SECOND asked before FIRST, against the listing's order; SECOND's answer on two pages
    asked = [SECOND, FIRST]
    answer_listing(http, accounts())
    read.answer_before(http, asked)
    second_first, *second_rest = read.records(SECOND)
    read.answer(http, SECOND, [second_first], second_rest)
    firsts = read.records(FIRST)[:1]
    read.answer(http, FIRST, firsts)

    # WHEN
    result = read.call(client, asked)

    # THEN
    assert raws(result) == [second_first, *second_rest, *firsts]
    assert sent(http) == [
        LISTING_REQUEST,
        *read.before(asked),
        read.request(SECOND),
        get(read.url(SECOND), cursor="page2"),
        read.request(FIRST),
    ]


@pytest.mark.parametrize("read", READS)
def test_a_record_of_another_account_holding_an_unreadable_value_raises_where_its_read_checks(
    client: Client, http: HttpMock, read: Read
):
    # GIVEN FIRST's read answering a record of SECOND whose number field can't be read
    answer_listing(http, accounts())
    read.answer_before(http, [FIRST])
    stray = edited(read.of(read.records(FIRST)[0], SECOND), **{read.number_field: UNREADABLE})
    read.answer(http, FIRST, [stray])

    # WHEN / THEN: a dividend's account is checked before the build, a position's and a lot's after
    with pytest.raises(read.foreign_unreadable) as raised:
        read.call(client, [FIRST])

    if isinstance(raised.value, UnexpectedResponseError):
        assert raised.value.body == stray
    else:
        assert str(raised.value).endswith(
            f".{read.number_field}: expected a decimal number; {ANSWER_CLAUSE}"
        )


@pytest.mark.parametrize("read", READS)
def test_the_same_unreadable_value_in_a_record_of_the_account_read_is_unreadable(
    client: Client, http: HttpMock, read: Read
):
    answer_listing(http, accounts())
    read.answer_before(http, [FIRST])
    own = edited(read.records(FIRST)[0], **{read.number_field: UNREADABLE})
    read.answer(http, FIRST, [own])

    with pytest.raises(UnreadableFieldError):
        read.call(client, [FIRST])


@pytest.mark.parametrize("read", READS)
def test_a_refusal_in_the_second_accounts_read_returns_nothing_and_sends_nothing_after(
    client: Client, http: HttpMock, read: Read
):
    # GIVEN three accounts asked; the second's read answers a record of the third
    asked = [FIRST, SECOND, THIRD]
    answer_listing(http, accounts())
    read.answer_before(http, asked)
    read.answer(http, FIRST, read.records(FIRST))
    read.answer(http, SECOND, [read.of(read.records(SECOND)[0], THIRD)])
    read.answer(http, THIRD, read.records(THIRD))

    # WHEN / THEN
    with pytest.raises(
        UnexpectedResponseError, match="names no account, or an account not asked for"
    ):
        read.call(client, asked)

    assert sent(http) == [
        LISTING_REQUEST,
        *read.before(asked),
        read.request(FIRST),
        read.request(SECOND),
    ]


@pytest.mark.parametrize("module", [positions, tax_lots, dividends], ids=lambda m: m.__name__)
def test_the_three_reads_share_the_one_per_account_read(module: ModuleType):
    assert vars(module)["read_each_account"] is account_reads.read_each_account


def test_the_holdings_figures_module_is_gone():
    assert importlib.util.find_spec("greenrobin_stocks._accounts._holdings.figures") is None
