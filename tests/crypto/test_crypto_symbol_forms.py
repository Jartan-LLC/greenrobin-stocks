"""An app crypto ``symbol`` names its pair by asset code or by ``"<ASSET>-<QUOTE>"``.

Either form, in any case and with surrounding spaces, reaches the same pair on the four symbol
reads and on an order. The pair form matches a listed pair's asset code and quote code, so it
picks the pair quoted in its currency where the asset code alone takes the first listed. A
pair-form miss names the symbol; an asset-code miss keeps its message, and a text holding
``-`` in any other shape is looked up as an asset code.
"""

import re
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    UnknownCryptoPairError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNTS_URL,
    DOGE_PAIR_ID,
    EUR_PAIR_ID,
    ORDERS_URL,
    PAIRS_URL,
    fixture,
    historicals_url,
    on_symbol,
    order_pair,
    order_quote,
    order_reply,
    pairs_page,
    posted_body,
    quote_url,
    quoted_pair,
    register_order_reads,
    sent_requests,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

HISTORICALS_QUERY = {"interval": "hour", "span": "week", "bounds": "24_7"}
FORMS = ["DOGE", " doge-usd ", "DOGE-USD", "\tDoge-Usd\n"]


def serve_reads(http: HttpMock, pairs: dict[str, Any]) -> None:
    """Answer the pairs read with ``pairs``, and the DOGE/USD pair's quote and historicals."""
    http.get(PAIRS_URL, query={}, json=pairs)
    http.get(quote_url(DOGE_PAIR_ID), json=order_quote())
    http.get(
        historicals_url(DOGE_PAIR_ID),
        query=HISTORICALS_QUERY,
        json=fixture("get_crypto_historicals", "002"),
    )


def reached_by_info(client: Client, http: HttpMock, symbol: str) -> object:
    return client.get_crypto_info(symbol).id


def reached_by_id(client: Client, http: HttpMock, symbol: str) -> object:
    return client.get_crypto_id(symbol)


def reached_by_quote(client: Client, http: HttpMock, symbol: str) -> object:
    client.get_crypto_quote(symbol)
    return sent_requests(http)[-1]


def reached_by_historicals(client: Client, http: HttpMock, symbol: str) -> object:
    client.get_crypto_historicals(symbol)
    return sent_requests(http)[-1]


# Each read, and what shows the DOGE/USD pair was the one reached.
READS: list[Any] = [
    pytest.param(reached_by_info, DOGE_PAIR_ID, id="get_crypto_info"),
    pytest.param(reached_by_id, DOGE_PAIR_ID, id="get_crypto_id"),
    pytest.param(reached_by_quote, ("GET", quote_url(DOGE_PAIR_ID)), id="get_crypto_quote"),
    pytest.param(
        reached_by_historicals,
        ("GET", historicals_url(DOGE_PAIR_ID)),
        id="get_crypto_historicals",
    ),
]
LOOKUPS: list[Any] = [
    pytest.param(on_symbol(lambda c, s: c.get_crypto_info(s)), id="get_crypto_info"),
    pytest.param(on_symbol(lambda c, s: c.get_crypto_id(s)), id="get_crypto_id"),
    pytest.param(on_symbol(lambda c, s: c.get_crypto_quote(s)), id="get_crypto_quote"),
    pytest.param(on_symbol(lambda c, s: c.get_crypto_historicals(s)), id="get_crypto_historicals"),
]


# Both forms reach the same pair


@pytest.mark.parametrize(("read", "reached"), READS)
@pytest.mark.parametrize("symbol", FORMS)
def test_each_form_reaches_the_same_pair_on_a_read(
    client: Client,
    http: HttpMock,
    read: Callable[[Client, HttpMock, str], object],
    reached: object,
    symbol: str,
):
    serve_reads(http, pairs_page(order_pair()))

    assert read(client, http, symbol) == reached


@pytest.mark.parametrize("symbol", FORMS)
def test_each_form_places_an_order_on_the_same_pair(client: Client, http: HttpMock, symbol: str):
    register_order_reads(http)
    http.post(ORDERS_URL, json=order_reply())

    client.order_buy_crypto_limit(symbol, "10", "0.010000")

    assert posted_body(http)["currency_pair_id"] == DOGE_PAIR_ID
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", PAIRS_URL), ("POST", ORDERS_URL)]


@pytest.mark.parametrize(("read", "reached"), READS)
def test_the_pair_form_matches_the_quote_code_not_the_first_asset_match(
    client: Client,
    http: HttpMock,
    read: Callable[[Client, HttpMock, str], object],
    reached: object,
):
    # GIVEN a DOGE pair quoted in euros listed before the DOGE/USD pair
    serve_reads(http, pairs_page(quoted_pair("EUR", EUR_PAIR_ID), order_pair()))

    # WHEN a read names the USD pair, THEN it reaches it, not the first DOGE pair
    assert read(client, http, "doge-usd") == reached


def test_the_asset_code_still_takes_the_first_pair_of_its_asset(client: Client, http: HttpMock):
    http.get(PAIRS_URL, query={}, json=pairs_page(quoted_pair("EUR", EUR_PAIR_ID), order_pair()))

    assert client.get_crypto_id("DOGE") == EUR_PAIR_ID


def test_the_pair_form_reaches_a_pair_quoted_in_another_currency(client: Client, http: HttpMock):
    http.get(PAIRS_URL, query={}, json=pairs_page(order_pair(), quoted_pair("EUR", EUR_PAIR_ID)))

    assert client.get_crypto_id(" doge-eur ") == EUR_PAIR_ID


# A miss names what was looked for


@pytest.mark.parametrize("lookup", LOOKUPS)
@pytest.mark.parametrize(
    ("symbol", "named"), [("DOGE-EUR", "DOGE-EUR"), (" nope-usd ", "NOPE-USD")]
)
def test_a_pair_form_miss_names_the_symbol(
    client: Client,
    http: HttpMock,
    lookup: Callable[[Client, str], object],
    symbol: str,
    named: str,
):
    http.get(PAIRS_URL, query={}, json=pairs_page(order_pair()))

    with pytest.raises(UnknownCryptoPairError) as raised:
        lookup(client, symbol)

    assert (raised.value.symbol, raised.value.crypto_id) == (named, None)
    assert str(raised.value) == f"no crypto pair has symbol {named!r}"
    assert sent_requests(http) == [("GET", PAIRS_URL)]


@pytest.mark.parametrize("lookup", LOOKUPS)
@pytest.mark.parametrize(
    ("symbol", "named"),
    [("nope", "NOPE"), ("-DOGE", "-DOGE"), ("DOGE-", "DOGE-"), ("a-b-c", "A-B-C")],
)
def test_any_other_text_is_an_asset_code_and_its_miss_keeps_the_asset_code_message(
    client: Client,
    http: HttpMock,
    lookup: Callable[[Client, str], object],
    symbol: str,
    named: str,
):
    http.get(PAIRS_URL, query={}, json=pairs_page(order_pair()))

    with pytest.raises(UnknownCryptoPairError) as raised:
        lookup(client, symbol)

    assert raised.value.symbol == named
    assert str(raised.value) == f"no crypto pair has asset code {named!r}"
    assert sent_requests(http) == [("GET", PAIRS_URL)]


def test_a_pair_form_order_miss_names_the_symbol_and_sends_no_order(client: Client, http: HttpMock):
    register_order_reads(http, pairs=pairs_page(quoted_pair("USD", EUR_PAIR_ID)))

    with pytest.raises(UnknownCryptoPairError) as raised:
        client.order_buy_crypto_limit("PEPE-USD", "10", "0.010000")

    assert str(raised.value) == "no crypto pair has symbol 'PEPE-USD'"
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", PAIRS_URL)]


# The pair form reads the quote code only of the pairs its asset code matches


def test_the_pair_found_without_an_id_is_named_by_the_pair_text(client: Client, http: HttpMock):
    without_id = order_pair()
    del without_id["id"]
    http.get(PAIRS_URL, query={}, json=pairs_page(without_id))

    with pytest.raises(IncompleteResponseError) as raised:
        client.get_crypto_id(" doge-usd ")

    assert (raised.value.field, raised.value.subject) == ("id", "DOGE-USD")


def test_another_asset_s_unreadable_quote_currency_doesn_t_stop_the_pair_form(
    client: Client, http: HttpMock
):
    other = quoted_pair("EUR", EUR_PAIR_ID)
    other["asset_currency"]["code"] = "BTC"
    other["quote_currency"] = "not a currency"
    http.get(PAIRS_URL, query={}, json=pairs_page(other, order_pair()))

    assert client.get_crypto_id("DOGE-USD") == DOGE_PAIR_ID


def test_an_unreadable_quote_code_of_the_asset_s_pair_raises(client: Client, http: HttpMock):
    unreadable = quoted_pair("EUR", EUR_PAIR_ID)
    unreadable["quote_currency"]["code"] = 5
    http.get(PAIRS_URL, query={}, json=pairs_page(unreadable, order_pair()))

    with pytest.raises(
        UnreadableFieldError,
        match=r"^CryptoCurrencyPair\.quote_currency\.code: expected a string"
        f"; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.get_crypto_id("DOGE-USD")
