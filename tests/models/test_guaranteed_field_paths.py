"""The paths of a guaranteed field that no area test shows keeping it filled in.

``test_guaranteed_fields`` cites one test per path of each field typed without ``None``; these
are the ones it cites here. Each pins what the code already does: a path refusing a record
without the field, keeping only records naming a value it sent, or setting the field itself.
Client cases run on ``Client`` and ``AsyncClient``.
"""

import re
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client, Dividend, UnexpectedResponseError
from greenrobin_stocks._models.base import build
from greenrobin_stocks._streaming.protocol import quote_updates, subscribed_symbols
from tests.accounts.records.support import (
    DIVIDENDS,
    FIRST,
    PORTFOLIOS,
    answer_listing,
    answer_pages,
    default_last,
    portfolio,
)
from tests.conftest import HttpMock
from tests.futures.fixtures import event_contract_payloads as events, futures_payloads as futures
from tests.support import ANSWER_CLAUSE, REMOVED, edited

pytestmark = pytest.mark.unit

INSTRUMENT = "https://api.robinhood.com/instruments/a0a0a0a0-0000-4000-8000-000000000001/"
MISMATCH = rf": the quotes don't match the ids sent; {re.escape(ANSWER_CLAUSE)}$"


@pytest.mark.parametrize(
    "found",
    [futures.SECOND_ID, None, REMOVED],
    ids=["another-id", "null", "absent"],
)
def test_a_futures_quote_by_symbol_naming_no_id_sent_raises(
    client: Client, http: HttpMock, found: object
):
    http.get(futures.CONTRACT_BY_SYMBOL_URL, json=futures.lookup_answer())
    sent = edited(futures.quote(), instrument_id=found)
    http.get(
        futures.QUOTES_URL,
        query={"ids": futures.CONTRACT_ID},
        json=futures.quotes_answer(futures.item(sent)),
    )

    with pytest.raises(UnexpectedResponseError, match=MISMATCH):
        client.get_futures_quote("ESZ26")


@pytest.mark.parametrize(
    "found",
    [events.SECOND_ID, None, REMOVED],
    ids=["another-id", "null", "absent"],
)
def test_an_event_contract_quote_by_id_naming_no_id_sent_raises(
    client: Client, http: HttpMock, found: object
):
    sent = edited(events.quote(), instrument_id=found)
    http.get(
        events.QUOTES_URL,
        query={"ids": events.CONTRACT_ID},
        json=events.quotes_answer(sent),
    )

    with pytest.raises(UnexpectedResponseError, match=MISMATCH):
        client.get_event_contract_quote_by_id(events.CONTRACT_ID)


def test_a_dividend_summary_of_no_counted_dividend_is_paid_a_decimal_zero(client: Client):
    pending = build(Dividend, {"instrument": INSTRUMENT, "state": "pending", "amount": "1.25"})

    summary = client.get_dividends_by_instrument(INSTRUMENT, [pending])

    assert summary is not None
    assert type(summary.amount_paid_to_date) is Decimal
    assert summary.amount_paid_to_date == 0


def test_a_user_profile_of_an_account_with_no_dividend_totals_a_decimal_zero(
    client: Client, http: HttpMock
):
    answer_listing(http, default_last())
    http.get(f"{PORTFOLIOS}{FIRST}/", json=portfolio(FIRST))
    answer_pages(http, DIVIDENDS, [], account_numbers=FIRST)

    summary = client.build_account_summary()

    assert type(summary.dividend_total) is Decimal
    assert summary.dividend_total == 0


def quote_event(**fields: Any) -> dict[str, Any]:
    return edited({"eventType": "Quote", "eventSymbol": "AAPL", "bidPrice": 1}, **fields)


@pytest.mark.parametrize(
    "symbol",
    [REMOVED, None, "", "NaN", "TSLA"],
    ids=["absent", "null", "empty", "no-value", "unsubscribed"],
)
def test_a_stream_quote_naming_no_subscribed_symbol_gives_no_update(symbol: object):
    message = {
        "type": "FEED_DATA",
        "channel": 1,
        "data": [quote_event(eventSymbol=symbol), quote_event()],
    }

    updates = quote_updates(message, subscribed_symbols(["AAPL"]))

    assert [update.symbol for update in updates] == ["AAPL"]
