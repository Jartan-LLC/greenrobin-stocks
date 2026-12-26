"""Futures quotes: one contract by symbol or id, and several by id in one request.

Payloads keep Robinhood's quote answer shape: a ``data`` list of ``{status, data}`` items,
snake_case quotes (``tests/futures/fixtures/futures_payloads.py``). Every case runs
on both clients.
"""

import datetime
import re
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    FuturesQuote,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownContract,
    UnknownContractError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.futures.fixtures.futures_payloads import (
    CONTRACT_BY_SYMBOL_URL,
    CONTRACT_ID,
    HEADER,
    QUOTES_URL,
    SECOND_ID,
    THIRD_ID,
    item,
    lookup_answer,
    quote,
    quotes_answer,
)
from tests.futures.support import (
    FAILURES,
    Failure,
    assert_not_logged_instead,
    on_client,
    sent_header,
    sent_query,
    sent_requests,
    watch_logs,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

PRICES = ("bid_price", "ask_price", "last_trade_price")
NOT_A_STR: Any = 5


def register_quotes(http: HttpMock, ids: str, *items: Any) -> None:
    http.get(QUOTES_URL, query={"ids": ids}, json=quotes_answer(*items))


# A quote reads as a model with exact prices and whole sizes


def test_a_quote_by_id_reads_as_a_model(client: Client, http: HttpMock):
    sent = quote(bid_price="0.000001", ask_price="6012.500000")
    register_quotes(http, CONTRACT_ID, item(sent))

    found = client.get_futures_quote_by_id(CONTRACT_ID.upper())

    assert isinstance(found, FuturesQuote)
    assert found.raw == sent
    for name in PRICES:
        value = getattr(found, name)
        assert isinstance(value, Decimal)
        assert value.as_tuple() == Decimal(sent[name]).as_tuple()
    assert (found.bid_size, found.ask_size, found.last_trade_size) == (12, 7, 1)
    assert all(isinstance(n, int) for n in (found.bid_size, found.ask_size))
    assert (found.instrument_id, found.symbol, found.state) == (
        CONTRACT_ID,
        "/ESZ26:XCME",
        "active",
    )
    assert found.out_of_band is False
    assert found.updated_at == datetime.datetime(
        2026, 11, 18, 15, 4, 5, 123000, tzinfo=datetime.UTC
    )
    assert found.last_trade_venue_timestamp == datetime.datetime(
        2026, 11, 18, 15, 4, 4, 900000, tzinfo=datetime.UTC
    )
    assert sent_requests(http) == [("GET", QUOTES_URL)]
    assert sent_query(http) == {"ids": CONTRACT_ID}
    assert sent_header(http, HEADER[0]) == [HEADER[1]]


def test_an_integral_float_size_reads_as_an_int(client: Client, http: HttpMock):
    register_quotes(http, CONTRACT_ID, item(quote(bid_size=12.0)))

    assert client.get_futures_quote_by_id(CONTRACT_ID).bid_size == 12


def test_a_fractional_size_raises_naming_the_field(client: Client, http: HttpMock):
    register_quotes(http, CONTRACT_ID, item(quote(bid_size="1.5")))

    with pytest.raises(UnreadableFieldError, match=r"^FuturesQuote\.bid_size: "):
        client.get_futures_quote_by_id(CONTRACT_ID)


def test_a_quote_by_symbol_looks_the_contract_up_then_reads_by_its_id(
    client: Client, http: HttpMock
):
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer())
    register_quotes(http, CONTRACT_ID, item(quote()))

    found = client.get_futures_quote(" esz26 ")

    assert found.instrument_id == CONTRACT_ID
    assert sent_requests(http) == [("GET", CONTRACT_BY_SYMBOL_URL), ("GET", QUOTES_URL)]
    assert sent_header(http, HEADER[0]) == [HEADER[1], HEADER[1]]


# A quote for a contract that doesn't exist raises


def test_a_quote_for_an_unknown_symbol_sends_no_quote_request(client: Client, http: HttpMock):
    http.get(CONTRACT_BY_SYMBOL_URL, status=404, json={})

    with pytest.raises(UnknownContractError, match=r"symbol 'ESZ26'"):
        client.get_futures_quote("ESZ26")

    assert sent_requests(http) == [("GET", CONTRACT_BY_SYMBOL_URL)]


def test_a_symbol_whose_contract_has_no_quote_raises_naming_the_symbol_and_the_found_id(
    client: Client, http: HttpMock
):
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer())
    register_quotes(http, CONTRACT_ID)

    with pytest.raises(
        UnknownContractError, match=r"^the futures contract with the symbol 'ESZ26' has no quote$"
    ) as raised:
        client.get_futures_quote(" esz26 ")

    assert (raised.value.symbol, raised.value.contract_id) == ("ESZ26", CONTRACT_ID)
    assert raised.value.__cause__ is None


def test_a_symbol_whose_quote_read_answers_404_raises_naming_the_found_id_chained(
    client: Client, http: HttpMock
):
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer())
    http.get(QUOTES_URL, status=404, json={"detail": "Not found."})

    with pytest.raises(UnknownContractError) as raised:
        client.get_futures_quote("ESZ26")

    assert (raised.value.symbol, raised.value.contract_id) == ("ESZ26", CONTRACT_ID)
    assert isinstance(raised.value.__cause__, RequestRefusedError)


@pytest.mark.parametrize(
    "answer",
    [quotes_answer(), quotes_answer(None), quotes_answer(item(None))],
    ids=["no-item", "null-item", "null-quote"],
)
def test_a_quote_by_id_with_no_quote_raises(client: Client, http: HttpMock, answer: Any):
    http.get(QUOTES_URL, json=answer)

    with pytest.raises(UnknownContractError) as raised:
        client.get_futures_quote_by_id(CONTRACT_ID)

    assert (raised.value.product, raised.value.contract_id) == ("futures", CONTRACT_ID)
    assert raised.value.__cause__ is None


def test_a_404_quote_raises_chained_from_the_refusal(client: Client, http: HttpMock):
    http.get(QUOTES_URL, status=404, json={"detail": "Not found."})

    with pytest.raises(UnknownContractError) as raised:
        client.get_futures_quote_by_id(CONTRACT_ID)

    assert isinstance(raised.value.__cause__, RequestRefusedError)


def test_a_quote_for_another_id_raises_as_malformed(client: Client, http: HttpMock):
    register_quotes(http, CONTRACT_ID, item(quote(SECOND_ID)))

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the quotes don't match the ids sent; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.get_futures_quote_by_id(CONTRACT_ID)


# Several quotes in one request, matched by id, in the order asked


def test_a_batch_sends_one_request_and_matches_by_id_not_position(client: Client, http: HttpMock):
    register_quotes(
        http,
        f"{CONTRACT_ID},{SECOND_ID},{THIRD_ID}",
        item(quote(THIRD_ID, bid_price="3")),
        item(quote(CONTRACT_ID, bid_price="1")),
        item(quote(SECOND_ID, bid_price="2")),
    )

    found = client.get_futures_quotes_by_id([CONTRACT_ID, SECOND_ID, CONTRACT_ID.upper(), THIRD_ID])

    assert [type(q) for q in found] == [FuturesQuote] * 3
    assert [(q.instrument_id, q.bid_price) for q in found if isinstance(q, FuturesQuote)] == [
        (CONTRACT_ID, Decimal(1)),
        (SECOND_ID, Decimal(2)),
        (THIRD_ID, Decimal(3)),
    ]
    assert len(http.calls) == 1
    assert sent_header(http, HEADER[0]) == [HEADER[1]]


def test_a_batch_of_one_str_is_one_id(client: Client, http: HttpMock):
    register_quotes(http, CONTRACT_ID, item(quote()))

    found = client.get_futures_quotes_by_id(CONTRACT_ID)

    assert [q.instrument_id for q in found if isinstance(q, FuturesQuote)] == [CONTRACT_ID]


# A left-out or null contract is reported, never raised for or dropped


def test_a_left_out_or_null_contract_gets_its_report(client: Client, http: HttpMock):
    register_quotes(
        http,
        f"{CONTRACT_ID},{SECOND_ID},{THIRD_ID}",
        None,
        item(quote(SECOND_ID)),
        item(None),
    )

    found = client.get_futures_quotes_by_id([CONTRACT_ID, SECOND_ID, THIRD_ID])

    assert found[0] == UnknownContract("futures", contract_id=CONTRACT_ID)
    assert isinstance(found[1], FuturesQuote)
    assert found[2] == UnknownContract("futures", contract_id=THIRD_ID)


def test_a_batch_of_only_unknown_contracts_returns_only_reports(client: Client, http: HttpMock):
    register_quotes(http, f"{CONTRACT_ID},{SECOND_ID}")

    found = client.get_futures_quotes_by_id([CONTRACT_ID, SECOND_ID])

    assert found == [
        UnknownContract("futures", contract_id=CONTRACT_ID),
        UnknownContract("futures", contract_id=SECOND_ID),
    ]


def test_a_batch_answered_with_an_error_raises_for_the_whole_call(client: Client, http: HttpMock):
    http.get(QUOTES_URL, status=400, json={"inactive_instruments": [CONTRACT_ID]})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_futures_quotes_by_id([CONTRACT_ID, SECOND_ID])

    assert raised.value.status == 400


# An answer that doesn't match the ids sent one to one raises as malformed


@pytest.mark.parametrize(
    "items",
    [
        [item(quote(CONTRACT_ID)), item(quote(THIRD_ID))],
        [item(quote(CONTRACT_ID)), item(quote(CONTRACT_ID.upper()))],
        [item(quote(CONTRACT_ID, instrument_id=None))],
    ],
    ids=["not-asked", "twice", "no-id"],
)
def test_a_batch_answer_not_one_to_one_raises(client: Client, http: HttpMock, items: list[Any]):
    register_quotes(http, f"{CONTRACT_ID},{SECOND_ID}", *items)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the quotes don't match the ids sent; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.get_futures_quotes_by_id([CONTRACT_ID, SECOND_ID])


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ([], "the answer has no data list"),
        ({"status": "SUCCESS"}, "the answer has no data list"),
        ({"data": {}}, "the answer has no data list"),
        (quotes_answer("text"), "a data item holds no quote"),
        (quotes_answer({"status": 1}), "a data item holds no quote"),
    ],
    ids=["list", "no-data", "data-object", "text-item", "no-data-key"],
)
def test_a_malformed_quotes_answer_raises(client: Client, http: HttpMock, answer: Any, reason: str):
    http.get(QUOTES_URL, json=answer)

    with pytest.raises(UnexpectedResponseError, match=rf": {reason}; {re.escape(ANSWER_CLAUSE)}$"):
        client.get_futures_quotes_by_id([CONTRACT_ID])


# No ids send nothing; a bad item is refused before sending; failures raise


@pytest.mark.parametrize("ids", [[], ()], ids=["list", "tuple"])
def test_no_ids_return_an_empty_list_and_send_nothing(client: Client, http: HttpMock, ids: Any):
    assert client.get_futures_quotes_by_id(ids) == []
    assert http.calls == []


# An id's refusal shows no part of the value: an account number may be typed for one.
CHARACTER_RULE = r"must hold none of / \? # , % \\; the value isn't shown"
SPACE_RULE = "must hold no whitespace or control character; the value isn't shown"


@pytest.mark.parametrize(
    ("ids", "error", "message"),
    [
        (5, TypeError, r"^contract_ids must be a str or an iterable of str, not int$"),
        ([CONTRACT_ID, 5], TypeError, r"^contract_ids\[1\] must be a str, not int$"),
        ([CONTRACT_ID, "  "], ValueError, r"^contract_ids\[1\] must not be empty or blank$"),
        ([f"{CONTRACT_ID},{SECOND_ID}"], ValueError, rf"^contract_ids\[0\] {CHARACTER_RULE}$"),
        ([CONTRACT_ID, ".."], ValueError, r"^contract_ids\[1\] must not be '\.' or '\.\.'$"),
        ([CONTRACT_ID, ".%2e"], ValueError, rf"^contract_ids\[1\] {CHARACTER_RULE}$"),
        ([CONTRACT_ID, "5QR 12345"], ValueError, rf"^contract_ids\[1\] {SPACE_RULE}$"),
    ],
    ids=[
        "not-iterable",
        "item-type",
        "blank-item",
        "comma",
        "dot-dot",
        "encoded-dot-dot",
        "spaced-account-number",
    ],
)
def test_a_bad_id_is_refused_before_sending(
    client: Client, http: HttpMock, ids: Any, error: type[Exception], message: str
):
    with pytest.raises(error, match=message):
        client.get_futures_quotes_by_id(ids)

    assert http.calls == []


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(on_client(lambda c: c.get_futures_quote_by_id(NOT_A_STR)), id="by-id"),
        pytest.param(on_client(lambda c: c.get_futures_quote("")), id="by-symbol"),
    ],
)
def test_a_bad_single_identifier_is_refused_before_sending(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    with pytest.raises((TypeError, ValueError)):
        call(client)

    assert http.calls == []


QUOTE_READS: list[Any] = [
    pytest.param(on_client(lambda c: c.get_futures_quote_by_id(CONTRACT_ID)), id="by-id"),
    pytest.param(on_client(lambda c: c.get_futures_quotes_by_id([CONTRACT_ID])), id="batch"),
    pytest.param(on_client(lambda c: c.get_futures_quote("ESZ26")), id="by-symbol"),
]


@pytest.mark.parametrize("call", QUOTE_READS)
@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_quote_request_raises(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
    failure: Failure,
):
    reply, expected = failure
    watch_logs(caplog)
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer())
    http.get(QUOTES_URL, **reply)

    with pytest.raises(expected) as raised:
        call(client)

    if "status" in reply:
        assert raised.value.status == reply["status"]
    assert sent_requests(http)[-1] == ("GET", QUOTES_URL)
    assert_not_logged_instead(caplog)


# Each call asks again


def test_each_batch_call_sends_a_new_request(client: Client, http: HttpMock):
    register_quotes(http, CONTRACT_ID, item(quote(bid_price="1")))
    register_quotes(http, CONTRACT_ID, item(quote(bid_price="2")))

    first, second = (client.get_futures_quotes_by_id(CONTRACT_ID)[0] for _ in range(2))

    assert isinstance(first, FuturesQuote)
    assert isinstance(second, FuturesQuote)
    assert (first.bid_price, second.bid_price) == (Decimal(1), Decimal(2))
    assert len(http.calls) == 2
