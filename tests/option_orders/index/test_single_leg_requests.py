"""Single-leg orders on an index option: the exact requests of every branch.

On both clients over the real placement, index lookup and account selection: the whole request
list by equality, sub-$1 prices, ``ref_id`` checked as a UUID4 and compared away. Every request
is served by the suite mock, which fails the run on any request it has no reply for.
"""

import pytest

from greenrobin_stocks import Client, OptionOrder
from tests.conftest import HttpMock
from tests.option_orders.index.payloads import (
    ACCOUNT_URLS,
    CONTRACT_METHODS,
    ID_METHODS,
    INDEX_SYMBOLS,
    INSTRUMENTS,
    LISTING,
    SECOND,
    XSP_CALL,
    account_read,
    answer_by_id,
    answer_one_chain,
    answer_placement,
    by_id_read,
    index_option,
    index_reads,
    one_chain_lookup,
    order_answer,
    order_post,
    requests,
    single_leg,
    single_leg_expected,
)

pytestmark = pytest.mark.unit


def test_a_limit_buy_by_contract_on_xsp_sends_the_lookup_the_listing_and_one_post(
    client: Client, http: HttpMock
):
    answer_one_chain(http, XSP_CALL)
    answer_placement(http)

    order = client.order_buy_option_limit(
        "xsp", 1, "open", "debit", "0.35", expiration_date="2026-01-02", strike="600",
        option_type="call",
    )  # fmt: skip

    assert requests(http) == [
        *one_chain_lookup(XSP_CALL),
        LISTING,
        order_post(single_leg_expected("order_buy_option_limit", XSP_CALL)),
    ]
    assert isinstance(order, OptionOrder)
    assert order.raw == order_answer()
    assert not any(url.startswith(INSTRUMENTS) or "None" in url for _, url, _, _ in requests(http))


@pytest.mark.parametrize("symbol", INDEX_SYMBOLS)
@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_each_contract_branch_on_each_index_sends_its_body(
    client: Client, http: HttpMock, name: str, symbol: str
):
    option = index_option(symbol)
    answer_one_chain(http, option)
    answer_placement(http)

    single_leg(client, name, option)

    assert requests(http) == [
        *one_chain_lookup(option),
        LISTING,
        order_post(single_leg_expected(name, option)),
    ]


@pytest.mark.parametrize("name", CONTRACT_METHODS)
def test_a_given_account_number_is_read_and_sent(client: Client, http: HttpMock, name: str):
    answer_one_chain(http, XSP_CALL)
    answer_placement(http, SECOND)

    single_leg(client, name, XSP_CALL, account_number=SECOND)

    assert requests(http) == [
        *one_chain_lookup(XSP_CALL),
        account_read(SECOND),
        order_post(single_leg_expected(name, XSP_CALL, account=ACCOUNT_URLS[1]), SECOND),
    ]


@pytest.mark.parametrize("name", ["order_buy_option_market", "order_sell_option_market"])
def test_a_market_order_on_an_index_sends_no_price_and_no_quote_request(
    client: Client, http: HttpMock, name: str
):
    answer_one_chain(http, XSP_CALL)
    answer_placement(http)

    single_leg(client, name, XSP_CALL)

    (post,) = [sent for sent in requests(http) if sent[0] == "POST"]
    assert "price" not in post[3]
    assert "stop_price" not in post[3]
    assert post[3]["type"] == "market"
    assert not any("marketdata" in url or "quotes" in url for _, url, _, _ in requests(http))


@pytest.mark.parametrize("name", ID_METHODS)
def test_each_by_id_twin_reads_the_index_option_by_id_only(
    client: Client, http: HttpMock, name: str
):
    answer_by_id(http, XSP_CALL)
    answer_placement(http)

    single_leg(client, name, XSP_CALL)

    assert requests(http) == [
        by_id_read(XSP_CALL),
        LISTING,
        order_post(single_leg_expected(name.removesuffix("_by_id"), XSP_CALL)),
    ]
    assert index_reads(http) == []
