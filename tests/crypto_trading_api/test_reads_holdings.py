"""The holdings read (ST-001 AC-001-4, SD-4) on both clients: every page, or a raise.

v1 writes the two quantities as JSON numbers, so the fixtures keep them to at most 15
significant digits and compare them by value (OQ-001's default).
"""

from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiHolding,
    RequestFailedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._crypto_trading_api.reads import HOLDINGS_PATH
from greenrobin_stocks._crypto_trading_api.signed import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_VERIFY_KEY,
    assert_signed,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

HOLDINGS = OFFICIAL_HOST + HOLDINGS_PATH
PAGE_2 = f"{HOLDINGS}?cursor=synthetic-c2"
NO_QUERY: dict[str, str] = {}


def holding(asset: str, total: float, available: float) -> dict[str, Any]:
    return {
        "account_number": "synthetic-crypto-0001",
        "asset_code": asset,
        "total_quantity": total,
        "quantity_available_for_trading": available,
    }


def page(results: list[Any], next_link: str | None = None) -> dict[str, Any]:
    return {"next": next_link, "previous": None, "results": results}


def keyed(client: Client) -> Client:
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def test_every_holding_from_every_page_with_decimal_quantities(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(
        HOLDINGS, query=NO_QUERY, json=page([holding("BTC", 0.00123456789012, 0.0012)], PAGE_2)
    )
    http.get(PAGE_2, json=page([holding("ETH", 1.5, 0), holding("DOGE", 12345.678901, 12345)]))

    holdings = keyed(client).get_crypto_api_holdings()

    assert all(isinstance(h, CryptoApiHolding) for h in holdings)
    assert [
        (h.asset_code, h.total_quantity, h.quantity_available_for_trading) for h in holdings
    ] == [
        ("BTC", Decimal("0.00123456789012"), Decimal("0.0012")),
        ("ETH", Decimal("1.5"), Decimal(0)),
        ("DOGE", Decimal("12345.678901"), Decimal(12345)),
    ]
    assert holdings[0].account_number == "synthetic-crypto-0001"
    assert [c.request.url.raw_path.decode() for c in http.calls] == [
        HOLDINGS_PATH,
        f"{HOLDINGS_PATH}?cursor=synthetic-c2",
    ]
    for call in http.calls:
        assert call.request.method == "GET"
        assert call.request.content == b""
        assert_signed(
            call.request,
            api_key=FAKE_API_KEY,
            verify_key=FAKE_VERIFY_KEY,
            now=harness_run.clock.now(),
        )


def test_no_holdings_give_an_empty_list(client: Client, http: HttpMock):
    http.get(HOLDINGS, query=NO_QUERY, json=page([]))

    assert keyed(client).get_crypto_api_holdings() == []


def test_a_failing_later_page_raises(client: Client, http: HttpMock):
    http.get(HOLDINGS, query=NO_QUERY, json=page([holding("BTC", 1, 1)], PAGE_2))
    http.get(PAGE_2, status=500, json={"type": "server_error", "errors": []})

    with pytest.raises(RequestFailedError):
        keyed(client).get_crypto_api_holdings()

    assert len(http.calls) == 2


def test_a_later_page_without_results_raises(client: Client, http: HttpMock):
    http.get(HOLDINGS, query=NO_QUERY, json=page([holding("BTC", 1, 1)], PAGE_2))
    http.get(PAGE_2, json={"next": None})

    with pytest.raises(UnexpectedResponseError):
        keyed(client).get_crypto_api_holdings()


def test_a_next_link_off_the_host_is_never_sent(client: Client, http: HttpMock):
    off_host = "https://elsewhere.example.com/api/v1/crypto/trading/holdings/"
    http.get(HOLDINGS, query=NO_QUERY, json=page([holding("BTC", 1, 1)], off_host))

    with pytest.raises(UnexpectedResponseError):
        keyed(client).get_crypto_api_holdings()

    assert len(http.calls) == 1
