"""The signed routines' path guard, on both clients.

Every path the official API's routines send must stay under ``/api/`` on the official host
once httpx2 builds it, so a path that breaks a rule is refused before anything is sent, and
no message holds the path, whose query may hold an account number.
"""

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._crypto_trading_api import order_calls, reads
from greenrobin_stocks._crypto_trading_api.signed import OFFICIAL_HOST, _check_path
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    ACCEPTED_PATHS,
    PLANTED_NUMBER,
    REFUSED_PATHS,
    keyed,
    pages,
    send,
)

pytestmark = pytest.mark.unit

ORDER_ID = "c0ffee00-0000-4000-8000-000000000001"


def run(client: Client, routine: str, path: object) -> object:
    return send(client, "GET", path) if routine == "request" else pages(client, path)


@pytest.mark.parametrize(("path", "kind"), REFUSED_PATHS)
@pytest.mark.parametrize("routine", ["request", "pages"])
def test_a_path_breaking_a_rule_is_refused_before_anything_is_sent(
    client: Client, http: HttpMock, path: object, kind: type[Exception], routine: str
):
    with pytest.raises(kind):
        run(keyed(client), routine, path)

    assert http.calls == []


@pytest.mark.parametrize(
    "path",
    [
        f"/api/../x/?account_number={PLANTED_NUMBER}",
        f"/api/..;/x/?account_number={PLANTED_NUMBER}",
    ],
)
def test_a_refusal_never_holds_the_path(client: Client, http: HttpMock, path: str):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is what is checked
        send(keyed(client), "GET", path)

    assert PLANTED_NUMBER not in str(raised.value)
    assert PLANTED_NUMBER not in repr(raised.value)
    assert http.calls == []


@pytest.mark.parametrize("path", ACCEPTED_PATHS)
def test_a_path_meeting_every_rule_is_sent(client: Client, http: HttpMock, path: str):
    route = path.partition("?")[0]
    http.get(OFFICIAL_HOST + route, json={})

    send(keyed(client), "GET", path)

    (call,) = http.calls
    assert call.request.url.raw_path.decode("ascii").partition("?")[0] == route


def test_every_internal_path_passes_the_guard():
    internal = [
        reads.ACCOUNT_PATH,
        reads.TRADING_PAIRS_PATH,
        reads.HOLDINGS_PATH,
        reads.BEST_BID_ASK_PATH,
        reads.ESTIMATED_PRICE_PATH,
        order_calls.PLACEMENT_PATH,
        order_calls.ORDERS_PATH,
        f"{order_calls.ORDERS_PATH}{ORDER_ID}/",
        f"{order_calls.ORDERS_PATH}{ORDER_ID}/cancel/",
        f"{reads.BEST_BID_ASK_PATH}?{reads._symbols_query(['BTC-USD', 'ETH-USD'])}",  # pyright: ignore[reportPrivateUsage]
    ]

    for path in internal:
        _check_path(path)


class _CleanRoute(str):
    """A ``str`` whose own methods show the guard a clean route while its text holds another."""

    __slots__ = ()

    def partition(self, sep: str) -> tuple[str, str, str]:
        return ("/api/v1/x/", "", "")

    def startswith(self, *args: object) -> bool:
        return True


@pytest.mark.parametrize("routine", ["request", "pages"])
def test_a_str_subclass_is_checked_on_its_text_not_its_own_methods(
    client: Client, http: HttpMock, routine: str
):
    with pytest.raises(ValueError, match=r"^path must have no '\.' or '\.\.' segment"):
        run(keyed(client), routine, _CleanRoute("/api/%2e%2e/admin/"))

    assert http.calls == []
