"""Crypto lookups when a request fails: the exception they raise today.

Issue #6 changes how a failed request reports, and these tests change with it.
"""

import pytest
import responses

import greenrobin_stocks as rh
from tests.conftest import API, CRYPTO_PAIR_ID, CRYPTO_SYMBOL, NUMMUS

pytestmark = pytest.mark.unit


def test_crypto_info_raises_type_error_when_the_currency_pairs_request_fails(
    http: responses.RequestsMock,
):
    http.get(f"{NUMMUS}/currency_pairs/", status=500)

    with pytest.raises(TypeError):
        rh.get_crypto_info(CRYPTO_SYMBOL)


def test_crypto_historicals_raises_type_error_when_the_historicals_request_fails(
    http: responses.RequestsMock, logged_in: None, crypto_api: None
):
    http.get(f"{API}/marketdata/forex/historicals/{CRYPTO_PAIR_ID}/", status=500)

    with pytest.raises(TypeError):
        rh.get_crypto_historicals(CRYPTO_SYMBOL)
