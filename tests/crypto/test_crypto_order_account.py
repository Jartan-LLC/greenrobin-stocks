"""Crypto orders with no crypto account (#90): the account read first, then nothing.

Every order method reads the crypto account before anything else. With none, it raises
``NoCryptoAccountError`` and sends no pairs, quote or order request; with one, the order
goes to its account and to the pair of the symbol, and Robinhood's reply is a model.
"""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoOrder,
    GreenrobinStocksError,
    MultipleProductAccountsError,
    NoCryptoAccountError,
    RequestFailedError,
    UnknownCryptoPairError,
    UnusableCryptoDataError,
)
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNT_ID,
    ACCOUNTS_URL,
    BRANCHES,
    DOGE_PAIR_ID,
    FEE_LISTS,
    ORDERS_URL,
    PAGE_FAILURES,
    PAIRS_URL,
    Branch,
    Failure,
    account,
    assert_not_logged_instead,
    count,
    order_quote,
    order_reply,
    page,
    pairs_page,
    posted_body,
    quote_url,
    register_order_reads,
    sent_requests,
    watch_logs,
)

pytestmark = pytest.mark.unit

NO_ACCOUNT_MESSAGE = (
    r"^this login has no crypto account: open one in Robinhood before trading crypto$"
)


def register_no_account(http: HttpMock) -> None:
    http.get(ACCOUNTS_URL, query={}, json={"next": None, "previous": None, "results": []})


# No crypto account raises after exactly one request, the account read


@pytest.mark.parametrize("branch", BRANCHES)
def test_no_crypto_account_raises_after_the_account_read_alone(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, branch: Branch
):
    watch_logs(caplog)
    register_no_account(http)

    with pytest.raises(NoCryptoAccountError, match=NO_ACCOUNT_MESSAGE):
        branch.call(client)

    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]
    assert_not_logged_instead(caplog)


# Several crypto accounts raise after exactly one request, the account read


@pytest.mark.parametrize("branch", BRANCHES)
def test_two_crypto_accounts_raise_after_the_account_read_alone(
    client: Client, http: HttpMock, branch: Branch
):
    http.get(ACCOUNTS_URL, query={}, json=page(account(), account(id="second")))

    with pytest.raises(MultipleProductAccountsError) as raised:
        branch.call(client)

    assert (raised.value.product, raised.value.listed) == ("crypto", 2)
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


# A failed account read raises the request path's exception, nothing else sent


@pytest.mark.parametrize("failure", PAGE_FAILURES)
@pytest.mark.parametrize("branch", BRANCHES)
def test_a_failed_account_read_raises_and_sends_nothing_else(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    branch: Branch,
    failure: Failure,
):
    watch_logs(caplog)
    reply, error = failure
    http.get(ACCOUNTS_URL, query={}, **reply)

    with pytest.raises(error):
        branch.call(client)

    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]
    assert_not_logged_instead(caplog)


# The base catches it; it is neither a refused argument nor a failed request


def test_the_base_catches_no_crypto_account(client: Client, http: HttpMock):
    register_no_account(http)

    with pytest.raises(GreenrobinStocksError) as caught:
        client.order_buy_crypto_limit("DOGE", "1", "0.01")

    assert type(caught.value) is NoCryptoAccountError
    assert not isinstance(caught.value, ValueError)
    assert not isinstance(caught.value, RequestFailedError)


# An account record without an id is unusable data, not "no account"


@pytest.mark.parametrize("missing", [None, ""], ids=["null", "empty"])
def test_an_account_without_id_is_unusable_data(client: Client, http: HttpMock, missing: Any):
    http.get(ACCOUNTS_URL, query={}, json={"next": None, "results": [account(id=missing)]})

    with pytest.raises(UnusableCryptoDataError) as caught:
        client.order_buy_crypto_limit("DOGE", "10", "0.010000")

    error = caught.value
    assert (error.symbol, error.pair_id, error.field) == ("DOGE", None, "CryptoAccount.id")
    assert error.args == ("cannot place a crypto order for 'DOGE': CryptoAccount.id is absent",)
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]


# The order goes to the account and the pair, once, with no quote on a limit


def test_a_limit_order_goes_to_the_account_and_pair_without_a_quote(client: Client, http: HttpMock):
    register_order_reads(http)
    http.post(ORDERS_URL, json=order_reply())

    client.order_buy_crypto_limit("DOGE", "10", "0.010000")

    body = posted_body(http)
    assert (body["account_id"], body["currency_pair_id"]) == (ACCOUNT_ID, DOGE_PAIR_ID)
    assert sent_requests(http) == [
        ("GET", ACCOUNTS_URL),
        ("GET", PAIRS_URL),
        ("POST", ORDERS_URL),
    ]
    assert ("GET", quote_url(DOGE_PAIR_ID)) not in sent_requests(http)


# The symbol is normalized; an unknown one raises after account and pairs


@pytest.mark.parametrize("symbol", ["doge", " DOGE ", "DoGe"])
def test_the_symbol_is_normalized_to_the_same_pair(client: Client, http: HttpMock, symbol: str):
    register_order_reads(http)
    http.post(ORDERS_URL, json=order_reply())

    client.order_buy_crypto_limit(symbol, "10", "0.010000")

    assert posted_body(http)["currency_pair_id"] == DOGE_PAIR_ID


@pytest.mark.parametrize("branch", BRANCHES)
def test_an_unknown_symbol_raises_after_the_account_and_pairs_reads(
    client: Client, http: HttpMock, branch: Branch
):
    register_order_reads(http, pairs=pairs_page())

    with pytest.raises(UnknownCryptoPairError) as caught:
        branch.call(client)

    assert caught.value.symbol == "DOGE"
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", PAIRS_URL)]


# Robinhood's reply is a CryptoOrder with exact kinds and .raw


@pytest.mark.parametrize("fees", FEE_LISTS)
@pytest.mark.parametrize("branch", BRANCHES)
def test_each_branch_returns_the_order_when_its_reply_carries_a_fees_list(
    client: Client, http: HttpMock, branch: Branch, fees: list[Any]
):
    register_order_reads(http, quote=order_quote() if branch.market else None)
    http.post(ORDERS_URL, status=201, json=order_reply(fees=fees))

    order = branch.call(client)

    assert isinstance(order, CryptoOrder)
    assert order.raw["fees"] == fees
    assert count(http, "POST", ORDERS_URL) == 1


def test_the_reply_reads_as_a_crypto_order(client: Client, http: HttpMock):
    register_order_reads(http)
    sent = order_reply()
    http.post(ORDERS_URL, json=order_reply())

    order = client.order_buy_crypto_limit("DOGE", "10", "0.010000")

    assert isinstance(order, CryptoOrder)
    assert order.raw == sent
    assert order.raw["synthetic_extra"] == "kept in raw"
    assert (order.id, order.ref_id, order.account_id, order.currency_pair_id) == (
        sent["id"],
        sent["ref_id"],
        ACCOUNT_ID,
        DOGE_PAIR_ID,
    )
    assert (order.side, order.type, order.state, order.time_in_force) == (
        "buy",
        "limit",
        "unconfirmed",
        "gtc",
    )
    for name in ("price", "quantity", "cumulative_quantity"):
        value = getattr(order, name)
        assert type(value) is Decimal
        assert value.as_tuple() == Decimal(sent[name]).as_tuple()
    assert order.created_at == datetime(
        2026, 1, 2, 3, 4, 5, 123456, tzinfo=timezone(timedelta(hours=-5))
    )
    assert order.updated_at == datetime(2026, 2, 3, 4, 5, 6, tzinfo=UTC)


def test_a_reply_with_absent_fields_reads_them_as_none(client: Client, http: HttpMock):
    register_order_reads(http)
    http.post(ORDERS_URL, json={"id": "synthetic-id", "price": None, "state": ""})

    order = client.order_buy_crypto_limit("DOGE", "10", "0.010000")

    assert order is not None
    assert (order.price, order.state, order.quantity, order.created_at) == (None,) * 4


# A reply with no body returns None


@pytest.mark.parametrize(
    "reply", [{"status": 204}, {"status": 200, "body": ""}], ids=["204", "empty-200"]
)
def test_a_reply_with_no_body_returns_none(client: Client, http: HttpMock, reply: dict[str, Any]):
    register_order_reads(http, quote=order_quote())
    http.post(ORDERS_URL, **reply)

    assert client.order_buy_crypto_by_quantity("DOGE", "10") is None
    assert sent_requests(http)[-1] == ("POST", ORDERS_URL)
