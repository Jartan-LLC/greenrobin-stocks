"""The open orders' first page's ``next`` link is judged by ``paginate``'s signed-link rule.

The first page is read alone (its refused ``limit`` is resent), so its link is judged apart:
by ``pagination.is_signed_link`` under the read's signed mode, then by ``checked_path`` on the
link's own text. A link the rule accepts and ``checked_path`` passes is followed to
``OFFICIAL_HOST`` plus that text; any other raises "the next link isn't one the read follows",
with ``status`` ``None``, and nothing more is sent. ``test_orders_open_pages.py`` holds the
links refused before this rule; this module holds the spellings of the official origin it
follows, and the two links ``checked_path`` still refuses on the first page though ``paginate``
follows them later.
"""

import re

import httpx2
import pytest

from greenrobin_stocks import Client, CryptoApiOrder, UnexpectedResponseError
from greenrobin_stocks._crypto_trading_api import order_reads, signed
from greenrobin_stocks._crypto_trading_api.order_reads import OPEN_ORDERS_PAGE_SIZE
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._request import pagination
from greenrobin_stocks._request.signing import SignedMode
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_READ,
    ON_ACCOUNT,
    ORDERS,
    ORDERS_URL,
    keyed,
    methods_sent,
    on_account,
    order,
    page,
    serve_account,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

LIMIT = str(OPEN_ORDERS_PAGE_SIZE)
SIZED = {**ON_ACCOUNT, "limit": LIMIT}
SIZED_FIRST = ("GET", f"{on_account(ORDERS)}&limit={LIMIT}")
# Page 2's path and query, as an official link names it.
PAGE_2 = f"{on_account(ORDERS)}&cursor=c2"
OFFICIAL_PAGE_2 = OFFICIAL_HOST + PAGE_2


def ids(orders: list[CryptoApiOrder]) -> list[str | None]:
    return [o.id for o in orders]


def spellings(route: str) -> list[object]:
    """``route`` after each spelling of the official origin ``paginate``'s rule accepts."""
    return [
        pytest.param(f"https://TRADING.ROBINHOOD.COM{route}", id="upper-host"),
        pytest.param(f"https://trading.robinhood.com:443{route}", id="explicit-443"),
        pytest.param(f"HTTPS://trading.robinhood.com{route}", id="upper-scheme"),
        pytest.param(f"https://trading.robinhood.com:{route}", id="empty-port"),
        pytest.param(f"https://@trading.robinhood.com{route}", id="empty-userinfo"),
    ]


def checked_path_refuses(cursor: str) -> list[object]:
    """Official links ``is_signed_link`` accepts and ``checked_path`` refuses."""
    return [
        pytest.param(
            f"{OFFICIAL_HOST}/api/v2/crypto/trading/%41orders/?account_number=x&cursor={cursor}",
            id="percent-letter-in-route",
        ),
        pytest.param(f"{OFFICIAL_HOST}{on_account(ORDERS)}&cursor={cursor} x", id="space-in-query"),
    ]


# The one predicate


def test_the_first_pages_link_is_judged_by_paginates_own_predicate():
    assert signed.is_signed_link is pagination.is_signed_link
    assert order_reads.next_page_path is signed.next_page_path


@pytest.mark.parametrize("verdict", [True, False], ids=["accepted", "refused"])
def test_the_predicates_verdict_on_the_first_pages_link_decides_whether_it_is_followed(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch, verdict: bool
):
    asked: list[tuple[httpx2.URL, SignedMode]] = []

    def spy(parsed: httpx2.URL, mode: SignedMode) -> bool:
        asked.append((parsed, mode))
        return verdict

    monkeypatch.setattr(signed, "is_signed_link", spy)
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, json=page([order(id="o-1")], OFFICIAL_PAGE_2))
    http.get(OFFICIAL_PAGE_2, json=page([order(id="o-2")]))

    if verdict:
        assert ids(keyed(client).get_all_open_crypto_api_orders()) == ["o-1", "o-2"]
    else:
        with pytest.raises(
            UnexpectedResponseError,
            match=rf": the next link isn't one the read follows; {re.escape(ANSWER_CLAUSE)}$",
        ):
            keyed(client).get_all_open_crypto_api_orders()

    [(parsed, mode)] = asked
    assert parsed == httpx2.URL(OFFICIAL_PAGE_2)
    assert (mode.host, mode.path_prefix) == ("trading.robinhood.com", "/api/")


# Spellings of the official origin: followed from the first page, as from any later page


@pytest.mark.parametrize("link", spellings(PAGE_2))
def test_a_first_page_link_spelling_the_official_origin_is_followed_to_its_path(
    client: Client, http: HttpMock, link: str
):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, json=page([order(id="o-1")], link))
    http.get(OFFICIAL_PAGE_2, json=page([order(id="o-2")]))

    open_orders = keyed(client).get_all_open_crypto_api_orders()

    assert ids(open_orders) == ["o-1", "o-2"]
    assert methods_sent(http) == [ACCOUNT_READ, SIZED_FIRST, ("GET", PAGE_2)]
    assert http.unmatched() == []


# Links checked_path refuses: refused from the first page, with nothing more sent


@pytest.mark.parametrize("link", checked_path_refuses("c2"))
def test_a_first_page_link_checked_path_refuses_is_refused_and_never_sent(
    client: Client, http: HttpMock, link: str
):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, json=page([order()], link))

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the next link isn't one the read follows; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        keyed(client).get_all_open_crypto_api_orders()

    assert raised.value.status is None
    assert methods_sent(http) == [ACCOUNT_READ, SIZED_FIRST]
    assert http.unmatched() == []


# The same links on a later page: paginate follows every one. The one asymmetry is the first
# page's checked_path, which refuses the percent-encoded route and the space in the query.


@pytest.mark.parametrize(
    "link", [*spellings(f"{on_account(ORDERS)}&cursor=c3"), *checked_path_refuses("c3")]
)
def test_paginate_follows_the_same_links_from_a_later_page(
    client: Client, http: HttpMock, link: str
):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, json=page([order(id="o-1")], OFFICIAL_PAGE_2))
    http.get(OFFICIAL_PAGE_2, json=page([order(id="o-2")], link))
    http.get(str(httpx2.URL(link)), json=page([order(id="o-3")]))

    assert ids(keyed(client).get_all_open_crypto_api_orders()) == ["o-1", "o-2", "o-3"]
    assert len(http.calls) == 4
    assert http.unmatched() == []
