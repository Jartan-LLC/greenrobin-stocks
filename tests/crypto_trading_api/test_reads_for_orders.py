"""The reads the official API's orders build on.

``trading_pairs_for_normalized_symbols`` takes symbols already normalized and sends them as
given, and ``_account`` is the account read; both run here through each client's driver.
``read_account_number`` reads only the account's number; ``test_orders_account.py`` runs it
through its callers. Each is v1 and package-private.
"""

from decimal import Decimal
from typing import Any

import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    Client,
    CryptoApiAccount,
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    CryptoApiTradingPair,
    RequestFailedError,
    UnexpectedResponseError,
    UnknownSymbol,
    _crypto_trading_api,
)
from greenrobin_stocks._crypto_trading_api import reads
from greenrobin_stocks._crypto_trading_api.reads import (
    _account,
    trading_pairs_for_normalized_symbols,
)
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_PRIVATE_KEY
from tests.harness import run_routine

pytestmark = pytest.mark.unit

PAIRS = OFFICIAL_HOST + reads.TRADING_PAIRS_PATH
ACCOUNT = OFFICIAL_HOST + reads.ACCOUNT_PATH
PAGE_2 = f"{PAIRS}?cursor=synthetic-c2"


def pair(name: str, /, **fields: Any) -> dict[str, Any]:
    return {
        "symbol": name,
        "quote_increment": "0.010000",
        "asset_increment": "0.000000010",
        "min_order_size": "0.000001000",
        "max_order_size": "20.0000000000",
        "status": "tradable",
        **fields,
    }


def page(results: list[Any], next_link: str | None = None) -> dict[str, Any]:
    return {"next": next_link, "previous": None, "results": results}


def keyed(client: Client) -> Client:
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def pairs_for(
    client: Client, symbols: tuple[str, ...]
) -> list[CryptoApiTradingPair | UnknownSymbol]:
    return run_routine(client, trading_pairs_for_normalized_symbols(client._state, symbols))


def test_the_pairs_of_normalized_symbols_in_their_order_over_every_page(
    client: Client, http: HttpMock
):
    http.get(
        PAIRS,
        query={"symbol": ["SOL-USD", "BTC-USD", "ZZZ-USD"]},
        json=page([pair("BTC-USD")], PAGE_2),
    )
    http.get(PAGE_2, json=page([pair("SOL-USD", status="sellonly")]))

    sol, btc, unknown = pairs_for(keyed(client), ("SOL-USD", "BTC-USD", "ZZZ-USD"))

    assert isinstance(sol, CryptoApiTradingPair)
    assert (sol.symbol, sol.status) == ("SOL-USD", "sellonly")
    assert isinstance(btc, CryptoApiTradingPair)
    assert btc.asset_increment is not None
    assert btc.asset_increment.as_tuple() == Decimal("0.000000010").as_tuple()
    assert btc.quote_increment is not None
    assert btc.quote_increment.as_tuple() == Decimal("0.010000").as_tuple()
    assert (btc.min_order_size, btc.max_order_size) == (Decimal("0.000001000"), Decimal(20))
    assert unknown == UnknownSymbol("ZZZ-USD")
    assert http.calls[0].request.url.raw_path.decode() == (
        f"{reads.TRADING_PAIRS_PATH}?symbol=SOL-USD&symbol=BTC-USD&symbol=ZZZ-USD"
    )


def test_symbols_are_sent_as_given_not_normalized_again(client: Client, http: HttpMock):
    http.get(PAIRS, query={"symbol": "btc-usd"}, json=page([pair("btc-usd")]))

    (entry,) = pairs_for(keyed(client), ("btc-usd",))

    assert isinstance(entry, CryptoApiTradingPair)


def test_no_symbols_give_an_empty_list_and_send_nothing(client: Client, http: HttpMock):
    assert pairs_for(client, ()) == []
    assert http.calls == []


def test_a_result_for_a_symbol_not_asked_raises(client: Client, http: HttpMock):
    http.get(PAIRS, json=page([pair("ETH-USD")]))

    with pytest.raises(UnexpectedResponseError):
        pairs_for(keyed(client), ("BTC-USD",))


def test_a_failing_page_raises(client: Client, http: HttpMock):
    http.get(PAIRS, query={"symbol": "BTC-USD"}, json=page([pair("BTC-USD")], PAGE_2))
    http.get(PAGE_2, status=500, json={"type": "server_error", "errors": []})

    with pytest.raises(RequestFailedError):
        pairs_for(keyed(client), ("BTC-USD",))


def test_read_account_returns_the_account_model(client: Client, http: HttpMock):
    http.get(ACCOUNT, json={"account_number": "synthetic-crypto-0001", "buying_power": "10.00"})

    account = run_routine(keyed(client), _account(client._state))

    assert isinstance(account, CryptoApiAccount)
    assert account.buying_power is not None
    assert account.buying_power.as_tuple() == Decimal("10.00").as_tuple()


def test_both_routines_raise_as_the_public_reads_do(client: Client, http: HttpMock):
    with pytest.raises(CryptoApiKeysMissingError):
        run_routine(client, _account(client._state))
    with pytest.raises(CryptoApiKeysMissingError):
        pairs_for(client, ("BTC-USD",))
    assert http.calls == []

    http.get(ACCOUNT, status=401, body="refused")
    http.get(PAIRS, status=401, body="refused")
    with pytest.raises(CryptoApiKeysRefusedError):
        run_routine(keyed(client), _account(client._state))
    with pytest.raises(CryptoApiKeysRefusedError):
        pairs_for(client, ("BTC-USD",))


@pytest.mark.parametrize(
    "name",
    [
        "trading_pairs_for_normalized_symbols",
        "refuses_the_symbol",
        "_account",
        "read_account_number",
    ],
)
def test_the_routines_are_in_no_all(name: str):
    assert callable(getattr(reads, name))
    assert name not in greenrobin_stocks.__all__
    assert name not in _crypto_trading_api.__all__
    assert name not in getattr(reads, "__all__", ())
