"""``InstrumentRef`` holds a symbol's instrument id, read from the quote's ``instrument_id`` alone.

The quote's ``instrument`` link is read by no consumer of a ref, so a quote without it still
gives its symbol's ref, and ``get_fundamentals`` its fundamentals. Every case runs on ``Client``
and ``AsyncClient`` through the harness.
"""

import dataclasses
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    Fundamentals,
    IncompleteResponseError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._market_data import InstrumentRef, instrument_refs_for_symbols
from tests.conftest import HttpMock
from tests.docstring_raises import raised
from tests.harness import run_routine
from tests.market_data.company.fixtures import (
    AAPL_ID,
    FUNDAMENTALS,
    MSFT_ID,
    fundamentals,
    fundamentals_request,
    quote,
    results,
)
from tests.market_data.lookups.fixtures import answer_quotes, quotes_request, sent

pytestmark = pytest.mark.unit

# Each way a quote can lack a field: the key left out, ``null`` or ``""``.
LACKING = pytest.mark.parametrize("lacking", ["absent", "null", "empty"])


def lacking_field(record: dict[str, Any], field: str, lacking: str) -> dict[str, Any]:
    """``record`` without ``field``, in the ``lacking`` way."""
    if lacking == "absent":
        del record[field]
    else:
        record[field] = None if lacking == "null" else ""
    return record


def test_an_instrument_ref_holds_its_symbol_and_id_only():
    assert [field.name for field in dataclasses.fields(InstrumentRef)] == ["symbol", "id"]


@LACKING
def test_a_quote_without_its_instrument_link_gives_its_ref(
    client: Client, http: HttpMock, lacking: str
):
    msft = lacking_field(quote("MSFT"), "instrument", lacking)
    answer_quotes(http, "AAPL,MSFT", json=results(quote(), msft))

    refs = run_routine(client, instrument_refs_for_symbols(client._state, ["AAPL", "MSFT"]))

    assert refs == [InstrumentRef("AAPL", AAPL_ID), InstrumentRef("MSFT", MSFT_ID)]
    assert sent(http) == [quotes_request("AAPL,MSFT")]


@LACKING
def test_get_fundamentals_reads_a_symbol_whose_quote_has_no_instrument_link(
    client: Client, http: HttpMock, lacking: str
):
    answer_quotes(http, "AAPL", json=results(lacking_field(quote(), "instrument", lacking)))
    record = fundamentals()
    http.get(FUNDAMENTALS, query={"symbols": "AAPL"}, json=results(record))

    [entry] = client.get_fundamentals(["AAPL"])

    assert isinstance(entry, Fundamentals)
    assert (entry.symbol, entry.raw) == ("AAPL", record)
    assert sent(http) == [quotes_request("AAPL"), fundamentals_request("AAPL")]


@LACKING
def test_a_quote_without_its_instrument_id_raises_naming_its_symbol(
    client: Client, http: HttpMock, lacking: str
):
    msft = lacking_field(quote("MSFT"), "instrument_id", lacking)
    answer_quotes(http, "AAPL,MSFT", json=results(quote(), msft))

    with pytest.raises(IncompleteResponseError) as raised_error:
        run_routine(client, instrument_refs_for_symbols(client._state, ["AAPL", "MSFT"]))

    assert (raised_error.value.field, raised_error.value.subject) == ("instrument_id", "MSFT")


@LACKING
def test_get_fundamentals_raises_for_a_quote_without_its_instrument_id_before_reading_any(
    client: Client, http: HttpMock, lacking: str
):
    answer_quotes(http, "AAPL", json=results(lacking_field(quote(), "instrument_id", lacking)))

    with pytest.raises(IncompleteResponseError) as raised_error:
        client.get_fundamentals(["AAPL"])

    assert (raised_error.value.field, raised_error.value.subject) == ("instrument_id", "AAPL")
    assert sent(http) == [quotes_request("AAPL")]


def test_instrument_refs_for_symbols_names_what_a_quote_answer_can_raise():
    assert {IncompleteResponseError, UnexpectedResponseError, UnreadableFieldError} <= raised(
        instrument_refs_for_symbols
    )
