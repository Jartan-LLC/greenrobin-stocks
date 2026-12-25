"""Crypto quotes: a model with exact prices, by pair id or through the pair lookup."""

import re
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoQuote,
    RequestRefusedError,
    UnknownCryptoPairError,
)
from tests.conftest import HttpMock
from tests.crypto.support import (
    FAILURES,
    PAIRS_URL,
    QUOTE_PAIR_ID,
    REFUSED_IDS,
    Failure,
    assert_not_logged_instead,
    assert_nothing_logged,
    fixture,
    on_client,
    pair,
    pairs_page,
    quote_url,
    sent_requests,
    watch_logs,
)

pytestmark = pytest.mark.unit

# The refusal holds no part of the id given.
REFUSED_ID_MESSAGE = "crypto_id must be one or more ASCII letters, digits or '-', not {!r}"
PRICES = ("ask_price", "bid_price", "mark_price", "high_price", "low_price", "open_price")


def register_btc(http: HttpMock) -> None:
    http.get(PAIRS_URL, query={}, json=pairs_page(pair("BTC", QUOTE_PAIR_ID)))


# The committed quote reads as a model


def test_a_quote_by_id_reads_as_a_model(client: Client, http: HttpMock):
    sent = fixture("get_crypto_quote_by_id")
    http.get(quote_url(QUOTE_PAIR_ID), json=fixture("get_crypto_quote_by_id"))

    quote = client.get_crypto_quote_by_id(QUOTE_PAIR_ID)

    assert isinstance(quote, CryptoQuote)
    assert quote.raw == sent
    for name in (*PRICES, "volume"):
        value = getattr(quote, name)
        assert isinstance(value, Decimal)
        assert value == Decimal(sent[name])
        assert value.as_tuple() == Decimal(sent[name]).as_tuple()
    assert quote.id == QUOTE_PAIR_ID
    assert quote.symbol == "BTCUSD"
    assert quote.updated_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert sent_requests(http) == [("GET", quote_url(QUOTE_PAIR_ID))]


# A fractional volume reads as a Decimal


def test_a_fractional_volume_reads(client: Client, http: HttpMock):
    http.get(
        quote_url(QUOTE_PAIR_ID),
        json={**fixture("get_crypto_quote_by_id"), "volume": "1234.5678"},
    )

    assert client.get_crypto_quote_by_id(QUOTE_PAIR_ID).volume == Decimal("1234.5678")


# A pair id holding anything but ASCII letters, digits and "-" is refused, nothing sent


@pytest.mark.parametrize("crypto_id", REFUSED_IDS)
def test_an_unusable_pair_id_is_refused_before_any_request(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, crypto_id: str
):
    watch_logs(caplog)

    with pytest.raises(ValueError, match=rf"^{re.escape(REFUSED_ID_MESSAGE.format(crypto_id))}$"):
        client.get_crypto_quote_by_id(crypto_id)

    assert http.calls == []
    assert_nothing_logged(caplog)


@pytest.mark.parametrize(("crypto_id", "kind"), [(None, "NoneType"), (7, "int"), (b"a", "bytes")])
def test_a_non_str_pair_id_is_refused_before_any_request(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, crypto_id: Any, kind: str
):
    watch_logs(caplog)

    with pytest.raises(TypeError, match=rf"^crypto_id must be a str, not {kind}$"):
        client.get_crypto_quote_by_id(crypto_id)

    assert http.calls == []
    assert_nothing_logged(caplog)


# A quote by symbol is the quote by its pair's id, the pairs read first


def test_a_quote_by_symbol_equals_the_quote_by_id(client: Client, http: HttpMock):
    register_btc(http)
    http.get(quote_url(QUOTE_PAIR_ID), json=fixture("get_crypto_quote_by_id"))

    by_symbol = client.get_crypto_quote(" btc ")
    by_id = client.get_crypto_quote_by_id(QUOTE_PAIR_ID)

    assert isinstance(by_symbol, CryptoQuote)
    assert by_symbol.raw == by_id.raw
    assert (by_symbol.id, by_symbol.ask_price, by_symbol.updated_at) == (
        by_id.id,
        by_id.ask_price,
        by_id.updated_at,
    )
    assert sent_requests(http)[:2] == [("GET", PAIRS_URL), ("GET", quote_url(QUOTE_PAIR_ID))]


def test_an_unknown_symbol_sends_no_quote_request(client: Client, http: HttpMock):
    register_btc(http)

    with pytest.raises(UnknownCryptoPairError) as raised:
        client.get_crypto_quote("DOGE")

    assert raised.value.symbol == "DOGE"
    assert sent_requests(http) == [("GET", PAIRS_URL)]


# A failed quote request raises the request path's exception

QUOTE_READERS: list[Any] = [
    pytest.param(
        on_client(lambda c: c.get_crypto_quote_by_id(QUOTE_PAIR_ID)),
        id="get_crypto_quote_by_id",
    ),
    pytest.param(on_client(lambda c: c.get_crypto_quote("BTC")), id="get_crypto_quote"),
]


@pytest.mark.parametrize("call", QUOTE_READERS)
@pytest.mark.parametrize(
    "failure",
    [
        pytest.param(
            ({"status": 404, "json": {"detail": "Not found."}}, RequestRefusedError), id="404"
        ),
        *FAILURES,
    ],
)
def test_a_failed_quote_request_raises(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
    failure: Failure,
):
    reply, expected = failure
    watch_logs(caplog)
    register_btc(http)
    http.get(quote_url(QUOTE_PAIR_ID), **reply)

    with pytest.raises(expected) as raised:
        call(client)

    if "status" in reply:
        assert raised.value.status == reply["status"]
    assert sent_requests(http)[-1] == ("GET", quote_url(QUOTE_PAIR_ID))
    assert_not_logged_instead(caplog)
