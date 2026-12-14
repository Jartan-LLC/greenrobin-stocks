"""The account read each call sends first, on both clients: the order reads, both cancels and
the holdings read.

The v2 order and holdings endpoints take the account's number, so every call that lists, reads
or cancels orders, or reads the holdings, reads the account the keys belong to first and takes
only its ``account_number``; the single cancel then reads the order by id on it. An answer with
no usable number, or that isn't an object, raises, and nothing more is sent; an account value
the call doesn't use stops nothing.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    CryptoApiKeysRefusedError,
    IncompleteResponseError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._crypto_trading_api.order_reads import OPEN_ORDERS_PAGE_SIZE
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_READ,
    HOLDINGS,
    ON_ACCOUNT,
    ORDER_ID,
    ORDERS,
    ORDERS_URL,
    account,
    keyed,
    methods_sent,
    on_account,
    order,
    page,
    serve_account,
)

pytestmark = pytest.mark.unit

ORDER_URL = f"{ORDERS_URL}{ORDER_ID}/"
CANCEL_URL = f"{ORDERS_URL}{ORDER_ID}/cancel/"


@dataclass(frozen=True)
class AccountCall:
    """One call that reads the account first, and the requests it sends after it."""

    call: Callable[[Client], object]
    serve: Callable[[HttpMock], None]
    sent: list[tuple[str, str]]


def serve_list(http: HttpMock) -> None:
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order()]))


def serve_open(http: HttpMock) -> None:
    query = {**ON_ACCOUNT, "limit": str(OPEN_ORDERS_PAGE_SIZE)}
    http.get(ORDERS_URL, query=query, json=page([order()]))


def serve_filtered(http: HttpMock) -> None:
    http.get(ORDERS_URL, query={**ON_ACCOUNT, "state": "open"}, json=page([order()]))


def serve_one(http: HttpMock) -> None:
    http.get(ORDER_URL, query=ON_ACCOUNT, json=order())


def serve_cancel(http: HttpMock) -> None:
    serve_one(http)
    http.post(CANCEL_URL, json="synthetic")


def serve_cancel_all(http: HttpMock) -> None:
    serve_list(http)
    http.post(CANCEL_URL, json="synthetic")


def serve_holdings(http: HttpMock) -> None:
    http.get(OFFICIAL_HOST + HOLDINGS, query=ON_ACCOUNT, json=page([]))


PATHS = {
    "list": AccountCall(
        lambda c: c.get_all_crypto_api_orders(), serve_list, [("GET", on_account(ORDERS))]
    ),
    "list-filtered": AccountCall(
        lambda c: c.get_all_crypto_api_orders(state="open"),
        serve_filtered,
        [("GET", f"{on_account(ORDERS)}&state=open")],
    ),
    "open": AccountCall(
        lambda c: c.get_all_open_crypto_api_orders(),
        serve_open,
        [("GET", f"{on_account(ORDERS)}&limit={OPEN_ORDERS_PAGE_SIZE}")],
    ),
    "one": AccountCall(
        lambda c: c.get_crypto_api_order_info(ORDER_ID),
        serve_one,
        [("GET", on_account(f"{ORDERS}{ORDER_ID}/"))],
    ),
    "cancel": AccountCall(
        lambda c: c.cancel_crypto_api_order(ORDER_ID),
        serve_cancel,
        [("GET", on_account(f"{ORDERS}{ORDER_ID}/")), ("POST", f"{ORDERS}{ORDER_ID}/cancel/")],
    ),
    "cancel-all": AccountCall(
        lambda c: c.cancel_all_crypto_api_orders(),
        serve_cancel_all,
        [("GET", on_account(ORDERS)), ("POST", f"{ORDERS}{ORDER_ID}/cancel/")],
    ),
    "holdings": AccountCall(
        lambda c: c.get_crypto_api_holdings(), serve_holdings, [("GET", on_account(HOLDINGS))]
    ),
}
PATH_PARAMS = [pytest.param(path, id=name) for name, path in PATHS.items()]


@pytest.mark.parametrize("path", PATH_PARAMS)
def test_each_call_reads_the_account_then_sends_its_number(
    client: Client, http: HttpMock, path: AccountCall
):
    serve_account(http)
    path.serve(http)

    path.call(keyed(client))

    assert methods_sent(http) == [ACCOUNT_READ, *path.sent]


@pytest.mark.parametrize("path", PATH_PARAMS)
def test_an_unreadable_account_field_the_call_doesnt_use_stops_nothing(
    client: Client, http: HttpMock, path: AccountCall
):
    serve_account(http, json=account(buying_power="synthetic", status=5))
    path.serve(http)

    path.call(keyed(client))

    assert methods_sent(http) == [ACCOUNT_READ, *path.sent]


@pytest.mark.parametrize("path", PATH_PARAMS)
@pytest.mark.parametrize(
    "number",
    [
        pytest.param("absent", id="absent"),
        pytest.param(None, id="null"),
        pytest.param("", id="empty"),
        pytest.param("  ", id="blank"),
        pytest.param(5, id="a-number"),
        pytest.param(["synthetic"], id="a-list"),
    ],
)
def test_an_account_with_no_usable_number_raises_and_sends_nothing_after_it(
    client: Client, http: HttpMock, path: AccountCall, number: object
):
    answer = account() if number == "absent" else account(account_number=number)
    if number == "absent":
        del answer["account_number"]
    serve_account(http, json=answer)

    with pytest.raises(IncompleteResponseError) as raised:
        path.call(keyed(client))

    assert (raised.value.field, raised.value.subject) == ("account_number", None)
    assert methods_sent(http) == [ACCOUNT_READ]


@pytest.mark.parametrize("path", PATH_PARAMS)
@pytest.mark.parametrize("answer", [["synthetic"], "synthetic", 5, True])
def test_an_account_answer_that_isnt_an_object_raises_and_sends_nothing_after_it(
    client: Client, http: HttpMock, path: AccountCall, answer: object
):
    serve_account(http, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        path.call(keyed(client))

    assert type(raised.value) is UnexpectedResponseError
    assert raised.value.body == answer
    assert methods_sent(http) == [ACCOUNT_READ]


@pytest.mark.parametrize("path", PATH_PARAMS)
@pytest.mark.parametrize(
    ("reply", "kind"),
    [
        pytest.param({"status": 401, "body": "synthetic"}, CryptoApiKeysRefusedError, id="401"),
        pytest.param({"status": 403, "json": {"detail": "x"}}, RequestRefusedError, id="403"),
        pytest.param({"status": 500, "json": {"detail": "x"}}, RequestRefusedError, id="500"),
        pytest.param({"body": "not json"}, UnexpectedResponseError, id="not-json"),
        pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
        pytest.param(
            {"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="transport"
        ),
    ],
)
def test_a_failed_account_read_raises_and_sends_nothing_after_it(
    client: Client, http: HttpMock, path: AccountCall, reply: dict[str, Any], kind: type[Exception]
):
    serve_account(http, **reply)

    with pytest.raises(kind) as raised:
        path.call(keyed(client))

    assert type(raised.value) is kind
    assert methods_sent(http) == [ACCOUNT_READ]


def test_the_account_is_read_on_every_call_never_kept(client: Client, http: HttpMock):
    serve_account(http, json=account(account_number="synthetic-account-0001"))
    serve_account(http, json=account(account_number="synthetic-account-0002"))
    http.get(ORDERS_URL, json=page([]))
    keyed(client)

    client.get_all_crypto_api_orders()
    client.get_all_crypto_api_orders()

    assert methods_sent(http) == [
        ACCOUNT_READ,
        ("GET", f"{ORDERS}?account_number=synthetic-account-0001"),
        ACCOUNT_READ,
        ("GET", f"{ORDERS}?account_number=synthetic-account-0002"),
    ]


def test_the_holdings_read_reads_the_account_on_every_call_never_kept(
    client: Client, http: HttpMock
):
    serve_account(http, json=account(account_number="synthetic-account-0001"))
    serve_account(http, json=account(account_number="synthetic-account-0002"))
    http.get(OFFICIAL_HOST + HOLDINGS, json=page([]))
    keyed(client)

    client.get_crypto_api_holdings()
    client.get_crypto_api_holdings()

    assert methods_sent(http) == [
        ACCOUNT_READ,
        ("GET", f"{HOLDINGS}?account_number=synthetic-account-0001"),
        ACCOUNT_READ,
        ("GET", f"{HOLDINGS}?account_number=synthetic-account-0002"),
    ]
