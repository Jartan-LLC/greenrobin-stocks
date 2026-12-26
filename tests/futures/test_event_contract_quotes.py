"""Event-contract quotes: one contract by id, and several by id in one request.

Payloads keep the shape of Robinhood's event-contract quote answer
(``tests/futures/fixtures/event_contract_payloads.py``): items holding the quote under their
own ``data`` key, or the quote itself. Every case runs on both clients.
"""

import datetime
import re
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    EventContractQuote,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownContract,
    UnknownContractError,
)
from tests.conftest import HttpMock
from tests.futures.fixtures.event_contract_payloads import (
    CONTRACT_ID,
    QUOTES_URL,
    SECOND_ID,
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

THIRD_ID = "e0e0e0e0-0000-4000-8000-000000000003"


def register_quotes(http: HttpMock, ids: str, *items: Any) -> None:
    http.get(QUOTES_URL, query={"ids": ids}, json=quotes_answer(*items))


# A quote reads as a model; a price below $1 reads exactly


@pytest.mark.parametrize("wrapped", [True, False], ids=["under-data", "bare"])
def test_a_quote_by_id_reads_as_a_model(client: Client, http: HttpMock, wrapped: bool):
    sent = quote()
    register_quotes(http, CONTRACT_ID, {"data": sent} if wrapped else sent)

    found = client.get_event_contract_quote_by_id(CONTRACT_ID.upper())

    assert isinstance(found, EventContractQuote)
    assert found.raw == sent
    assert found.yes_ask_price == Decimal("0.37")
    assert (found.instrument_id, found.symbol) == (CONTRACT_ID, "SYNTHETIC-YES")
    assert found.updated_at == datetime.datetime(2026, 11, 18, 15, 4, 5, tzinfo=datetime.UTC)
    assert found.raw["synthetic_extra"] == "kept in raw"
    assert sent_requests(http) == [("GET", QUOTES_URL)]
    assert sent_query(http) == {"ids": CONTRACT_ID}
    # Only futures requests are known to carry the contract-protected header.
    assert sent_header(http, "rh-contract-protected") == [None]


def test_a_price_sent_as_a_decimal_string_reads_exactly(client: Client, http: HttpMock):
    register_quotes(http, CONTRACT_ID, {"data": quote(yes_ask_price="0.010")})

    price = client.get_event_contract_quote_by_id(CONTRACT_ID).yes_ask_price

    assert price is not None
    assert price.as_tuple() == Decimal("0.010").as_tuple()


# A quote for a contract that doesn't exist raises


@pytest.mark.parametrize(
    "answer",
    [quotes_answer(), quotes_answer(None), quotes_answer({"data": None})],
    ids=["no-item", "null-item", "null-quote"],
)
def test_a_quote_with_no_quote_for_the_id_raises(client: Client, http: HttpMock, answer: Any):
    http.get(QUOTES_URL, json=answer)

    with pytest.raises(
        UnknownContractError, match=r"^no event contract quote was found for the id "
    ) as raised:
        client.get_event_contract_quote_by_id(CONTRACT_ID)

    assert (raised.value.product, raised.value.contract_id) == ("event contracts", CONTRACT_ID)


def test_a_404_quote_raises_chained_from_the_refusal(client: Client, http: HttpMock):
    http.get(QUOTES_URL, status=404, json={"detail": "Not found."})

    with pytest.raises(UnknownContractError) as raised:
        client.get_event_contract_quote_by_id(CONTRACT_ID)

    assert isinstance(raised.value.__cause__, RequestRefusedError)


# Several quotes in one request, matched by id, in the order asked


def test_a_batch_sends_one_request_and_matches_by_id_not_position(client: Client, http: HttpMock):
    register_quotes(
        http,
        f"{CONTRACT_ID},{SECOND_ID}",
        quote(SECOND_ID, yes_ask_price=0.6),
        {"data": quote(CONTRACT_ID, yes_ask_price=0.4)},
    )

    found = client.get_event_contract_quotes_by_id([CONTRACT_ID, SECOND_ID, CONTRACT_ID])

    assert [
        (q.instrument_id, q.yes_ask_price) for q in found if isinstance(q, EventContractQuote)
    ] == [(CONTRACT_ID, Decimal("0.4")), (SECOND_ID, Decimal("0.6"))]
    assert len(http.calls) == 1


# A left-out or null contract is reported


def test_a_left_out_or_null_contract_gets_its_report(client: Client, http: HttpMock):
    register_quotes(http, f"{CONTRACT_ID},{SECOND_ID},{THIRD_ID}", None, {"data": quote(SECOND_ID)})

    found = client.get_event_contract_quotes_by_id([CONTRACT_ID, SECOND_ID, THIRD_ID])

    assert found[0] == UnknownContract("event contracts", contract_id=CONTRACT_ID)
    assert isinstance(found[1], EventContractQuote)
    assert found[2] == UnknownContract("event contracts", contract_id=THIRD_ID)


# An answer not one to one raises as malformed


@pytest.mark.parametrize(
    "items",
    [[quote(THIRD_ID)], [quote(CONTRACT_ID), quote(CONTRACT_ID)], [{"symbol": "X"}]],
    ids=["not-asked", "twice", "no-id"],
)
def test_a_batch_answer_not_one_to_one_raises(client: Client, http: HttpMock, items: list[Any]):
    register_quotes(http, f"{CONTRACT_ID},{SECOND_ID}", *items)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the quotes don't match the ids sent; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.get_event_contract_quotes_by_id([CONTRACT_ID, SECOND_ID])


@pytest.mark.parametrize(
    "answer",
    [[], {}, quotes_answer(["text"]), quotes_answer({"data": "text"})],
    ids=["list", "no-data", "list-item", "text-data"],
)
def test_a_malformed_answer_raises(client: Client, http: HttpMock, answer: Any):
    http.get(QUOTES_URL, json=answer)

    with pytest.raises(UnexpectedResponseError):
        client.get_event_contract_quotes_by_id([CONTRACT_ID])


# No ids send nothing; a bad id is refused before sending; failures raise


def test_no_ids_return_an_empty_list_and_send_nothing(client: Client, http: HttpMock):
    assert client.get_event_contract_quotes_by_id([]) == []
    assert http.calls == []


REFUSALS: list[Any] = [
    pytest.param(
        on_client(lambda c: c.get_event_contract_quotes_by_id([CONTRACT_ID, ""])),
        r"^contract_ids\[1\] must not be empty or blank$",
        id="batch",
    ),
    pytest.param(
        on_client(lambda c: c.get_event_contract_quote_by_id(f"{CONTRACT_ID}#x")),
        r"^contract_id must hold none of / \? # , % \\; the value isn't shown$",
        id="single",
    ),
    pytest.param(
        on_client(lambda c: c.get_event_contract_quote_by_id(".")),
        r"^contract_id must not be '\.' or '\.\.'$",
        id="single-dot",
    ),
    pytest.param(
        on_client(lambda c: c.get_event_contract_quote_by_id("%2e%2e")),
        r"^contract_id must hold none of / \? # , % \\; the value isn't shown$",
        id="single-encoded-dot-dot",
    ),
]


@pytest.mark.parametrize(("call", "message"), REFUSALS)
def test_a_bad_id_is_refused_before_sending(
    client: Client, http: HttpMock, call: Callable[[Client], object], message: str
):
    with pytest.raises(ValueError, match=message):
        call(client)

    assert http.calls == []


READS: list[Any] = [
    pytest.param(on_client(lambda c: c.get_event_contract_quote_by_id(CONTRACT_ID)), id="by-id"),
    pytest.param(on_client(lambda c: c.get_event_contract_quotes_by_id(CONTRACT_ID)), id="batch"),
]


@pytest.mark.parametrize("call", READS)
@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_request_raises(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
    failure: Failure,
):
    reply, expected = failure
    watch_logs(caplog)
    http.get(QUOTES_URL, **reply)

    with pytest.raises(expected):
        call(client)

    assert_not_logged_instead(caplog)


# Each call asks again


def test_each_call_sends_a_new_request(client: Client, http: HttpMock):
    register_quotes(http, CONTRACT_ID, quote(yes_ask_price=0.1))
    register_quotes(http, CONTRACT_ID, quote(yes_ask_price=0.2))

    prices = [client.get_event_contract_quote_by_id(CONTRACT_ID).yes_ask_price for _ in range(2)]

    assert prices == [Decimal("0.1"), Decimal("0.2")]
    assert len(http.calls) == 2
