"""App crypto's renamed names: ``CryptoCurrencyPair`` and ``get_crypto_quote_by_id``.

Both 4.0.0 renames have no alias: the old names are neither exported nor client methods.
"""

import typing
from collections.abc import Callable

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, CryptoCurrencyPair, CryptoQuote, _crypto
from tests.conftest import HttpMock
from tests.crypto.support import (
    DOGE_PAIR_ID,
    PAIRS_URL,
    fixture,
    on_client,
    pair,
    pairs_page,
    quote_url,
    sent_requests,
)

pytestmark = pytest.mark.unit


# The pair model is exported under its app crypto name only


def test_the_pair_model_is_exported_as_crypto_currency_pair():
    assert "CryptoCurrencyPair" in greenrobin_stocks.__all__
    assert "CryptoCurrencyPair" in _crypto.__all__
    assert _crypto.CryptoCurrencyPair is CryptoCurrencyPair


def test_the_old_pair_model_name_is_gone():
    assert "CurrencyPair" not in greenrobin_stocks.__all__
    assert "CurrencyPair" not in _crypto.__all__
    assert not hasattr(_crypto, "CurrencyPair")


# The quote by id is read through its new name, and the old one is no method


def test_a_quote_by_id_sends_one_get_to_the_quote_url(client: Client, http: HttpMock):
    http.get(quote_url(DOGE_PAIR_ID), json=fixture("get_crypto_quote_by_id"))

    quote = client.get_crypto_quote_by_id(DOGE_PAIR_ID)

    assert isinstance(quote, CryptoQuote)
    assert sent_requests(http) == [("GET", quote_url(DOGE_PAIR_ID))]


@pytest.mark.parametrize("client_class", [Client, AsyncClient])
def test_no_client_has_get_crypto_quote_from_id(client_class: type[object]):
    assert hasattr(client_class, "get_crypto_quote_by_id")
    assert not hasattr(client_class, "get_crypto_quote_from_id")


# The pair reads return the renamed model, and say so in their annotations


PAIR_READS = [
    pytest.param(on_client(lambda c: c.get_crypto_info("DOGE")), id="get_crypto_info"),
    pytest.param(on_client(lambda c: c.get_crypto_info_by_id(DOGE_PAIR_ID)), id="by_id"),
    pytest.param(on_client(lambda c: c.get_crypto_currency_pairs()[-1]), id="currency_pairs"),
]


@pytest.mark.parametrize("read", PAIR_READS)
def test_a_pair_read_returns_a_crypto_currency_pair(
    client: Client, http: HttpMock, read: Callable[[Client], object]
):
    http.get(PAIRS_URL, query={}, json=pairs_page(pair("DOGE", DOGE_PAIR_ID)))

    result = read(client)

    assert isinstance(result, CryptoCurrencyPair)


@pytest.mark.parametrize("client_class", [Client, AsyncClient])
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("get_crypto_currency_pairs", list[CryptoCurrencyPair]),
        ("get_crypto_info", CryptoCurrencyPair),
        ("get_crypto_info_by_id", CryptoCurrencyPair),
    ],
)
def test_a_pair_read_is_annotated_with_crypto_currency_pair(
    client_class: type[object], name: str, expected: object
):
    assert typing.get_type_hints(getattr(client_class, name))["return"] == expected
