"""The six crypto calls that send no account read the crypto account listing first.

``get_crypto_positions``, ``get_open_crypto_positions``, ``get_all_crypto_orders``,
``get_all_open_crypto_orders``, ``cancel_all_crypto_orders`` and
``export_completed_crypto_orders`` read the listing, then the read they made before. With
several crypto accounts listed they raise, and nothing else is sent; with one or none they
keep their read unfiltered. The listing's entry is never built, so a listed account a field
can't read, or a null entry, fails none of them. The calls that name one order read no listing.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    MultipleProductAccountsError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNTS_URL,
    HOLDINGS_URL,
    ORDERS_URL,
    account,
    on_client,
    order_cancel_url,
    page,
    sent_requests,
)

pytestmark = pytest.mark.unit

Call = Callable[[Client, Path], object]
# A case: the call, the URL of the read it makes after the listing, and that read's query.
Case = tuple[Call, str, dict[str, str]]


def on_folder(call: Call) -> Call:
    """Return ``call`` as is: a case's call on its client and a folder, typed."""
    return call


ALL: dict[str, str] = {}
NONZERO = {"nonzero": "true"}
CASES: list[Any] = [
    pytest.param(
        (on_folder(lambda c, _: c.get_crypto_positions()), HOLDINGS_URL, ALL), id="positions"
    ),
    pytest.param(
        (
            on_folder(lambda c, _: c.get_open_crypto_positions()),
            HOLDINGS_URL,
            NONZERO,
        ),
        id="open-positions",
    ),
    pytest.param((on_folder(lambda c, _: c.get_all_crypto_orders()), ORDERS_URL, ALL), id="orders"),
    pytest.param(
        (on_folder(lambda c, _: c.get_all_open_crypto_orders()), ORDERS_URL, ALL), id="open-orders"
    ),
    pytest.param(
        (on_folder(lambda c, _: c.cancel_all_crypto_orders()), ORDERS_URL, ALL), id="cancel-all"
    ),
    pytest.param(
        (on_folder(lambda c, folder: c.export_completed_crypto_orders(folder)), ORDERS_URL, ALL),
        id="export",
    ),
]


@pytest.mark.parametrize("case", CASES)
def test_several_crypto_accounts_raise_after_the_listing_alone(
    client: Client, http: HttpMock, tmp_path: Path, case: Case
):
    call, url, query = case
    http.get(ACCOUNTS_URL, query={}, json=page(account(), account(id="second")))
    http.get(url, query=query, json=page())

    with pytest.raises(MultipleProductAccountsError) as raised:
        call(client, tmp_path)

    assert (raised.value.product, raised.value.listed) == ("crypto", 2)
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("case", CASES)
def test_crypto_accounts_on_different_pages_are_counted_together(
    client: Client, http: HttpMock, tmp_path: Path, case: Case
):
    call, url, query = case
    next_page = f"{ACCOUNTS_URL}?cursor=synthetic-page-2"
    http.get(ACCOUNTS_URL, query={}, json={**page(account()), "next": next_page})
    http.get(next_page, json=page(account(id="second")))
    http.get(url, query=query, json=page())

    with pytest.raises(MultipleProductAccountsError) as raised:
        call(client, tmp_path)

    assert raised.value.listed == 2
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", ACCOUNTS_URL)]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize(
    "listed",
    [
        pytest.param([account()], id="one-account"),
        pytest.param([account(created_at=["not a time"])], id="one-unreadable-account"),
        pytest.param([None], id="one-null-entry"),
        pytest.param([], id="no-account"),
    ],
)
def test_one_or_no_crypto_account_keeps_the_read_after_the_listing(
    client: Client, http: HttpMock, tmp_path: Path, case: Case, listed: list[Any]
):
    call, url, query = case
    http.get(ACCOUNTS_URL, query={}, json=page(*listed))
    http.get(url, query=query, json=page())

    call(client, tmp_path)

    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", url)]
    assert dict(http.calls[1].request.url.params) == query


def test_the_unreadable_account_above_fails_the_profile_read(client: Client, http: HttpMock):
    # The account the case above lists is one the profile read can't build.
    http.get(ACCOUNTS_URL, query={}, json=page(account(created_at=["not a time"])))

    with pytest.raises(UnreadableFieldError, match=r"CryptoAccount\.created_at"):
        client.load_crypto_profile()


# Each failure: the listing's reply, and the exception the call raises.
FAILED_LISTINGS: list[Any] = [
    pytest.param(({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError), id="500"),
    pytest.param(({"json": {"next": None}}, UnexpectedResponseError), id="no-results"),
]


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("failure", FAILED_LISTINGS)
def test_a_failed_listing_read_raises_with_nothing_else_sent(
    client: Client,
    http: HttpMock,
    tmp_path: Path,
    case: Case,
    failure: tuple[dict[str, Any], type[Exception]],
):
    call, url, query = case
    reply, expected = failure
    http.get(ACCOUNTS_URL, query={}, **reply)
    http.get(url, query=query, json=page())

    with pytest.raises(expected):
        call(client, tmp_path)

    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]
    assert list(tmp_path.iterdir()) == []


ORDER_ID = "0dde0000-0000-4000-8000-000000000001"
# Each call that names one order: the call, and the one request it sends.
SINGLE_ORDER_CALLS: list[Any] = [
    pytest.param(
        (
            on_client(lambda c: c.get_crypto_order_info(ORDER_ID)),
            ("GET", f"{ORDERS_URL}{ORDER_ID}/"),
        ),
        id="info",
    ),
    pytest.param(
        (
            on_client(lambda c: c.cancel_crypto_order(ORDER_ID)),
            ("POST", order_cancel_url(ORDER_ID)),
        ),
        id="cancel",
    ),
]


@pytest.mark.parametrize("case", SINGLE_ORDER_CALLS)
def test_the_single_order_calls_read_no_listing(
    client: Client, http: HttpMock, case: tuple[Callable[[Client], object], tuple[str, str]]
):
    call, request = case
    http.get(f"{ORDERS_URL}{ORDER_ID}/", json={"id": ORDER_ID})
    http.post(order_cancel_url(ORDER_ID), json={})

    call(client)

    assert sent_requests(http) == [request]
