"""Every cancel-all puts the open orders it couldn't name in ``CancelAllError.body``.

With no failed cancel, ``body`` is the open-order read's: the records of the open orders not
cancelled, each once, which a caller needs to find them. Stock's cancel-all is pinned in
``tests/stock_orders/cancels/test_cancel_all.py``; these cover the option, app crypto and
Crypto Trading API cancel-alls.
"""

from typing import Any

import pytest

from greenrobin_stocks import CancelAllError, Client
from tests.conftest import HttpMock
from tests.crypto import support as crypto
from tests.crypto_trading_api import orders_support as api
from tests.option_orders.history import fixtures as option

pytestmark = pytest.mark.unit


def assert_body_is_the_record(error: CancelAllError, url: str, record: object) -> None:
    """``error`` comes from the open-order read at ``url``, its ``body`` the one record left."""
    assert (error.failed_ids, error.uncancelled) == ((), 1)
    assert (error.method, error.url, error.status) == ("GET", url, None)
    assert error.body == [record]


def test_option_cancel_all_puts_the_unnamed_record_in_body(client: Client, http: HttpMock):
    first, unnamed = option.open_order(0), option.open_order_without_id(2)
    option.register_listing(http)
    http.get(
        option.OPTION_ORDERS_URL, query=option.account_query(), json=option.page(first, unnamed)
    )
    http.post(f"{option.OPTION_ORDERS_URL}{first['id']}/cancel/", json={})

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    assert_body_is_the_record(raised.value, option.OPTION_ORDERS_URL, unnamed)


def test_crypto_cancel_all_puts_the_unnamed_record_in_body(client: Client, http: HttpMock):
    unnamed = crypto.open_order(crypto.ORDER_ID_B, id=None)
    crypto.register_crypto_account(http)
    http.get(
        crypto.ORDERS_URL, query={}, json=crypto.page(crypto.open_order(crypto.ORDER_ID_A), unnamed)
    )
    http.post(crypto.order_cancel_url(crypto.ORDER_ID_A), json={})

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_crypto_orders()

    assert_body_is_the_record(raised.value, crypto.ORDERS_URL, unnamed)


def test_crypto_api_cancel_all_puts_the_unnamed_record_in_body(client: Client, http: HttpMock):
    unnamed: dict[str, Any] = api.order(id=None)
    api.serve_account(http)
    http.get(api.ORDERS_URL, query=api.ON_ACCOUNT, json=api.page([api.order(id="A"), unnamed]))
    http.post(f"{api.ORDERS_URL}A/cancel/", body="")

    with pytest.raises(CancelAllError) as raised:
        api.keyed(client).cancel_all_crypto_api_orders()

    assert_body_is_the_record(raised.value, api.ORDERS_URL, unnamed)
