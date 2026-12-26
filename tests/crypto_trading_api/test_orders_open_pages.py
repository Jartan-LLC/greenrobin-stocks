"""The open orders read in pages of ``OPEN_ORDERS_PAGE_SIZE`` through v2's ``limit``, on both clients.

The account is read once; the first page goes alone with ``limit``. When Robinhood refuses that
first page with 400 or 422, it is sent once more without ``limit``, and the history is read at
Robinhood's default page size, as cancel-all reads it. Otherwise the first page's ``next`` link
must stay on the official API's paths before it is followed. The ``next`` links here carry
``cursor`` and ``limit``, as cursor-paged list APIs write them (unmeasured live).
"""

import re

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiKeysRefusedError,
    CryptoApiOrder,
    RequestRefusedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._crypto_trading_api.order_reads import OPEN_ORDERS_PAGE_SIZE
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_NUMBER,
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
    without,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

LIMIT = str(OPEN_ORDERS_PAGE_SIZE)
# The first page's query on the paged read, and the request it makes.
SIZED = {**ON_ACCOUNT, "limit": LIMIT}
SIZED_FIRST = ("GET", f"{on_account(ORDERS)}&limit={LIMIT}")
DEFAULT_FIRST = ("GET", on_account(ORDERS))
# Later pages of the paged read, as its next links name them.
SIZED_PAGE_2 = f"{on_account(ORDERS_URL)}&cursor=synthetic-c2&limit={LIMIT}"
SIZED_PAGE_3 = f"{on_account(ORDERS_URL)}&cursor=synthetic-c3&limit={LIMIT}"
# A later page of the default-size read, after a refused limit.
DEFAULT_PAGE_2 = f"{on_account(ORDERS_URL)}&cursor=synthetic-d2"
BAD_REQUEST = {"type": "validation_error", "errors": [{"attr": "limit", "detail": "synthetic"}]}


def ids(orders: list[CryptoApiOrder]) -> list[str | None]:
    return [o.id for o in orders]


def sent_path(url: str) -> str:
    return url.removeprefix(ORDERS_URL.removesuffix(ORDERS))


def full_pages(prefix: str, count: int) -> list[dict[str, object]]:
    """``count`` filled orders, with the ids ``{prefix}-0`` on."""
    return [order(id=f"{prefix}-{n}", state="filled") for n in range(count)]


# Every open order, over pages of 100, each page asked with limit and none with state


def test_a_history_over_three_pages_sends_limit_on_every_page_and_keeps_every_open_order(
    client: Client, http: HttpMock
):
    first = [
        order(id="o-open"),
        order(id="o-pending", state="pending"),
        *full_pages("p1", OPEN_ORDERS_PAGE_SIZE - 2),
    ]
    second = [
        order(id="o-unknown", state="synthetic_state"),
        *full_pages("p2", OPEN_ORDERS_PAGE_SIZE - 1),
    ]
    third = [without(order(id="o-stateless"), "state"), order(id="o-canceled", state="canceled")]
    assert len(first) == len(second) == OPEN_ORDERS_PAGE_SIZE
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, json=page(first, SIZED_PAGE_2))
    http.get(SIZED_PAGE_2, json=page(second, SIZED_PAGE_3))
    http.get(SIZED_PAGE_3, json=page(third))

    open_orders = keyed(client).get_all_open_crypto_api_orders()

    assert ids(open_orders) == ["o-open", "o-pending", "o-unknown", "o-stateless"]
    assert methods_sent(http) == [
        ACCOUNT_READ,
        SIZED_FIRST,
        ("GET", sent_path(SIZED_PAGE_2)),
        ("GET", sent_path(SIZED_PAGE_3)),
    ]
    for call in http.calls[1:]:
        assert call.request.url.params.get_list("limit") == [LIMIT]
        assert "state" not in call.request.url.params
    for call in http.calls:
        assert call.request.content == b""


def test_one_page_with_no_next_is_the_whole_history(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, json=page([order(id="o-1"), order(id="o-2", state="failed")]))

    assert ids(keyed(client).get_all_open_crypto_api_orders()) == ["o-1"]
    assert methods_sent(http) == [ACCOUNT_READ, SIZED_FIRST]


def test_an_empty_next_link_ends_the_read(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, json=page([order(id="o-1")], ""))

    assert ids(keyed(client).get_all_open_crypto_api_orders()) == ["o-1"]
    assert len(http.calls) == 2


# A first page whose limit Robinhood refuses: sent again once without it, at the default size


@pytest.mark.parametrize("status", [400, 422])
def test_a_refused_limit_resends_the_first_page_without_it_then_reads_the_default_pages(
    client: Client, http: HttpMock, status: int
):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, status=status, json=BAD_REQUEST)
    http.get(
        ORDERS_URL,
        query=ON_ACCOUNT,
        json=page([order(id="o-1"), order(id="o-ended", state="filled")], DEFAULT_PAGE_2),
    )
    http.get(DEFAULT_PAGE_2, json=page([order(id="o-2", state="pending")]))

    open_orders = keyed(client).get_all_open_crypto_api_orders()

    assert ids(open_orders) == ["o-1", "o-2"]
    assert methods_sent(http) == [
        ACCOUNT_READ,
        SIZED_FIRST,
        DEFAULT_FIRST,
        ("GET", sent_path(DEFAULT_PAGE_2)),
    ]


@pytest.mark.parametrize("status", [400, 422])
def test_a_refused_resend_raises_its_refusal(client: Client, http: HttpMock, status: int):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, status=status, json=BAD_REQUEST)
    http.get(ORDERS_URL, query=ON_ACCOUNT, status=400, json={"errors": ["synthetic resend"]})

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_all_open_crypto_api_orders()

    assert raised.value.status == 400
    assert raised.value.body == {"errors": ["synthetic resend"]}
    assert raised.value.__context__ is None
    assert methods_sent(http) == [ACCOUNT_READ, SIZED_FIRST, DEFAULT_FIRST]


@pytest.mark.parametrize("status", [400, 422])
def test_a_refused_later_page_raises_with_no_resend(client: Client, http: HttpMock, status: int):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, json=page([order(id="o-1")], SIZED_PAGE_2))
    http.get(SIZED_PAGE_2, status=status, json=BAD_REQUEST)

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_all_open_crypto_api_orders()

    assert raised.value.status == status
    assert methods_sent(http) == [ACCOUNT_READ, SIZED_FIRST, ("GET", sent_path(SIZED_PAGE_2))]


def test_a_401_on_the_first_page_raises_the_keys_refused_error_with_no_resend(
    client: Client, http: HttpMock
):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, status=401, json={"type": "client_error", "errors": []})

    with pytest.raises(CryptoApiKeysRefusedError) as raised:
        keyed(client).get_all_open_crypto_api_orders()

    assert raised.value.status == 401
    assert methods_sent(http) == [ACCOUNT_READ, SIZED_FIRST]


@pytest.mark.parametrize("status", [403, 404, 500])
def test_another_refusal_of_the_first_page_raises_with_no_resend(
    client: Client, http: HttpMock, status: int
):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, status=status, json={"errors": []})

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_all_open_crypto_api_orders()

    assert raised.value.status == status
    assert methods_sent(http) == [ACCOUNT_READ, SIZED_FIRST]


# A first page the read can't use


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"next": None}, id="no-results"),
        pytest.param({"next": None, "results": "synthetic"}, id="results-not-a-list"),
        pytest.param([order()], id="not-an-object"),
    ],
)
def test_a_first_page_without_a_results_list_raises(client: Client, http: HttpMock, answer: object):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the page has no results list; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        keyed(client).get_all_open_crypto_api_orders()

    assert raised.value.body == answer
    assert len(http.calls) == 2


# A first page's next link off the official API's paths: refused, and nothing more is sent

OFF_PATH_LINKS = [
    pytest.param(f"https://elsewhere.example.com{on_account(ORDERS)}&cursor=c2", id="another-host"),
    pytest.param(
        f"https://trading.robinhood.com.example.com{on_account(ORDERS)}&cursor=c2",
        id="host-as-a-prefix",
    ),
    pytest.param(
        f"https://synthetic@trading.robinhood.com{on_account(ORDERS)}&cursor=c2", id="userinfo"
    ),
    pytest.param(
        f"https://trading.robinhood.com@elsewhere.example.com{on_account(ORDERS)}&cursor=c2",
        id="host-as-userinfo",
    ),
    pytest.param(
        f"https://trading.robinhood.com:8443{on_account(ORDERS)}&cursor=c2", id="another-port"
    ),
    pytest.param(f"http://trading.robinhood.com{on_account(ORDERS)}&cursor=c2", id="plain-http"),
    pytest.param(
        f"https://trading.robinhood.com/v2/crypto/trading/orders/?account_number={ACCOUNT_NUMBER}",
        id="outside-api",
    ),
    pytest.param(
        f"https://trading.robinhood.com/api/../v2/orders/?account_number={ACCOUNT_NUMBER}",
        id="dot-dot-segment",
    ),
    pytest.param(
        f"https://trading.robinhood.com/api/%2e%2e/orders/?account_number={ACCOUNT_NUMBER}",
        id="encoded-dot-dot",
    ),
    pytest.param(f"{on_account(ORDERS)}&cursor=c2", id="a-path-not-a-link"),
    pytest.param(5, id="a-number"),
    pytest.param(["synthetic"], id="a-list"),
]


@pytest.mark.parametrize("link", OFF_PATH_LINKS)
def test_a_next_link_off_the_official_paths_is_refused_and_never_sent(
    client: Client, http: HttpMock, link: object
):
    serve_account(http)
    http.get(ORDERS_URL, query=SIZED, json=page([order()], link))  # pyright: ignore[reportArgumentType]

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the next link isn't one the read follows; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        keyed(client).get_all_open_crypto_api_orders()

    assert raised.value.status is None
    assert methods_sent(http) == [ACCOUNT_READ, SIZED_FIRST]
    assert http.unmatched() == []


# Cancel-all keeps its request: the open orders at Robinhood's default page size


def test_cancel_all_reads_its_first_page_without_limit(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(state="filled")]))

    assert keyed(client).cancel_all_crypto_api_orders() == []

    assert methods_sent(http) == [ACCOUNT_READ, DEFAULT_FIRST]
    assert "limit" not in http.calls[1].request.url.params


def test_the_page_size_is_100():
    assert OPEN_ORDERS_PAGE_SIZE == 100
