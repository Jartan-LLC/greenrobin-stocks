"""The holdings read on both clients: the account read, then every page of v2's holdings on the
account's number, or a raise.

v2 writes the two quantities as decimal strings, which read exactly.
"""

from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiHolding,
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._crypto_trading_api.signed import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_NUMBER,
    ACCOUNT_READ,
    HOLDINGS,
    ON_ACCOUNT,
    keyed,
    methods_sent,
    on_account,
    page,
    serve_account,
)
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_VERIFY_KEY, assert_signed
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

HOLDINGS_URL = OFFICIAL_HOST + HOLDINGS
# Page 2's link, as v2 might write it: the account's number and a cursor.
PAGE_2_QUERY = {"account_number": ACCOUNT_NUMBER, "cursor": "synthetic-c2"}
PAGE_2 = f"{HOLDINGS_URL}?account_number={ACCOUNT_NUMBER}&cursor=synthetic-c2"


def holding(asset: str, total: str, available: str) -> dict[str, Any]:
    return {
        "account_number": ACCOUNT_NUMBER,
        "asset_code": asset,
        "total_quantity": total,
        "quantity_available_for_trading": available,
    }


def serve_first_page(http: HttpMock, results: list[Any], next_link: str | None = None) -> None:
    serve_account(http)
    http.get(HOLDINGS_URL, query=ON_ACCOUNT, json=page(results, next_link))


def test_the_account_is_read_then_one_signed_get_on_its_number(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    serve_first_page(http, [holding("BTC", "0.5", "0.25")])

    keyed(client).get_crypto_api_holdings()

    assert methods_sent(http) == [ACCOUNT_READ, ("GET", on_account(HOLDINGS))]
    for call in http.calls:
        assert call.request.content == b""
        assert_signed(
            call.request,
            api_key=FAKE_API_KEY,
            verify_key=FAKE_VERIFY_KEY,
            now=harness_run.clock.now(),
        )


def test_decimal_string_quantities_read_exactly(client: Client, http: HttpMock):
    serve_first_page(http, [holding("BTC", "0.000012345678901234567", "0.000012345678901234")])

    (btc,) = keyed(client).get_crypto_api_holdings()

    assert isinstance(btc, CryptoApiHolding)
    assert (btc.account_number, btc.asset_code) == (ACCOUNT_NUMBER, "BTC")
    assert btc.total_quantity == Decimal("0.000012345678901234567")
    assert btc.quantity_available_for_trading == Decimal("0.000012345678901234")


def test_every_page_is_read_signed_over_its_own_query_in_page_order(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    serve_first_page(http, [holding("BTC", "1.5", "1")], PAGE_2)
    http.get(
        HOLDINGS_URL,
        query=PAGE_2_QUERY,
        json=page([holding("ETH", "2", "0"), holding("DOGE", "12345.678901", "12345")]),
    )

    holdings = keyed(client).get_crypto_api_holdings()

    assert [(h.asset_code, h.total_quantity) for h in holdings] == [
        ("BTC", Decimal("1.5")),
        ("ETH", Decimal(2)),
        ("DOGE", Decimal("12345.678901")),
    ]
    assert methods_sent(http) == [
        ACCOUNT_READ,
        ("GET", on_account(HOLDINGS)),
        ("GET", f"{on_account(HOLDINGS)}&cursor=synthetic-c2"),
    ]
    for call in http.calls:
        assert_signed(
            call.request,
            api_key=FAKE_API_KEY,
            verify_key=FAKE_VERIFY_KEY,
            now=harness_run.clock.now(),
        )


def test_no_holdings_give_an_empty_list(client: Client, http: HttpMock):
    serve_first_page(http, [])

    assert keyed(client).get_crypto_api_holdings() == []


def test_a_refused_later_page_raises_request_refused_with_its_status(
    client: Client, http: HttpMock
):
    serve_first_page(http, [holding("BTC", "1", "1")], PAGE_2)
    http.get(HOLDINGS_URL, query=PAGE_2_QUERY, status=400, json={"type": "client_error"})

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_crypto_api_holdings()

    assert raised.value.status == 400
    assert len(http.calls) == 3


def test_a_failing_later_page_raises(client: Client, http: HttpMock):
    serve_first_page(http, [holding("BTC", "1", "1")], PAGE_2)
    http.get(HOLDINGS_URL, query=PAGE_2_QUERY, status=500, json={"type": "server_error"})

    with pytest.raises(RequestFailedError):
        keyed(client).get_crypto_api_holdings()

    assert len(http.calls) == 3


def test_a_later_page_without_results_raises(client: Client, http: HttpMock):
    serve_first_page(http, [holding("BTC", "1", "1")], PAGE_2)
    http.get(HOLDINGS_URL, query=PAGE_2_QUERY, json={"next": None})

    with pytest.raises(UnexpectedResponseError):
        keyed(client).get_crypto_api_holdings()


def test_a_next_link_off_the_host_is_never_sent(client: Client, http: HttpMock):
    off_host = f"https://elsewhere.example.com{HOLDINGS}?cursor=synthetic-c2"
    serve_first_page(http, [holding("BTC", "1", "1")], off_host)

    with pytest.raises(UnexpectedResponseError):
        keyed(client).get_crypto_api_holdings()

    assert len(http.calls) == 2
