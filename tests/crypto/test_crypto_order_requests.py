"""Exact crypto order requests: one test per branch, and by-dollar sizing.

Each branch (every wrapper, and ``order_crypto`` market and limit, by quantity and by
dollar amount, on each side) sends its reads in order and one POST whose URL and every body
key and value are asserted, with prices below $1 that the rounding changes. By-dollar
quantities are never under the amount at the reference price, and over it by less than one step
there; a market order's reference is its quote, not the collared price it sends.
"""

import json
from collections.abc import Callable
from decimal import Decimal

import pytest

from greenrobin_stocks import Client, RequestRefusedError
from tests.conftest import UUID, HttpMock
from tests.crypto.support import (
    ACCOUNT_ID,
    ACCOUNTS_URL,
    BRANCHES,
    DOGE_PAIR_ID,
    HOLDINGS_URL,
    ORDERS_URL,
    PAIRS_URL,
    QUANTITY_STEP,
    QUOTE_PRICE,
    Branch,
    on_client,
    order_quote,
    order_reply,
    posted_body,
    quote_url,
    register_order_reads,
    sent_requests,
)

pytestmark = pytest.mark.unit

STEP = Decimal(QUANTITY_STEP)


def register(http: HttpMock, branch: Branch) -> None:
    register_order_reads(http, quote=order_quote() if branch.market else None)
    http.post(ORDERS_URL, json=order_reply())


# Every branch's URL, request order and every body key and value


@pytest.mark.parametrize("branch", BRANCHES)
def test_each_branch_sends_its_exact_request(client: Client, http: HttpMock, branch: Branch):
    register(http, branch)

    branch.call(client)

    quote = [("GET", quote_url(DOGE_PAIR_ID))] if branch.market else []
    assert sent_requests(http) == [
        ("GET", ACCOUNTS_URL),
        ("GET", PAIRS_URL),
        *quote,
        ("POST", ORDERS_URL),
    ]
    post = http.calls[-1].request
    assert str(post.url) == ORDERS_URL
    assert post.headers["Content-Type"] == "application/json"
    body = posted_body(http)
    assert list(body) == [
        "account_id",
        "currency_pair_id",
        "price",
        "quantity",
        "ref_id",
        "side",
        "time_in_force",
        "type",
    ]
    ref_id = body.pop("ref_id")
    assert UUID.match(ref_id)
    assert body == {
        "account_id": ACCOUNT_ID,
        "currency_pair_id": DOGE_PAIR_ID,
        "price": branch.price,
        "quantity": branch.quantity,
        "side": branch.side,
        "time_in_force": "gtc",
        "type": "market" if branch.market else "limit",
    }
    assert Decimal(branch.price) < 1


@pytest.mark.parametrize("branch", BRANCHES)
def test_each_call_sends_a_fresh_ref_id(client: Client, http: HttpMock, branch: Branch):
    register(http, branch)

    branch.call(client)
    branch.call(client)

    ref_ids = [
        posted["ref_id"]
        for posted in (
            json.loads(call.request.content) for call in http.calls if call.request.method == "POST"
        )
    ]
    assert len(ref_ids) == 2
    assert ref_ids[0] != ref_ids[1]


GTC_VARIANTS = ["gtc", "GTC", " gtc", "Gtc\t"]


@pytest.mark.parametrize("time_in_force", GTC_VARIANTS)
def test_a_limit_order_sends_gtc_in_any_case_or_spacing_as_gtc(
    client: Client, http: HttpMock, time_in_force: str
):
    register_order_reads(http)
    http.post(ORDERS_URL, json=order_reply())

    client.order_sell_crypto_limit("DOGE", "10", "0.01", time_in_force=time_in_force)

    assert posted_body(http)["time_in_force"] == "gtc"


def with_time_in_force(call: Callable[[Client, str], object]) -> Callable[[Client, str], object]:
    """Return ``call`` as is: an order call given a ``time_in_force``, its lambda typed."""
    return call


@pytest.mark.parametrize("time_in_force", GTC_VARIANTS)
@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            with_time_in_force(
                lambda c, v: c.order_buy_crypto_by_quantity("DOGE", "10", time_in_force=v)
            ),
            id="order_buy_crypto_by_quantity",
        ),
        pytest.param(
            with_time_in_force(
                lambda c, v: c.order_sell_crypto_by_quantity("DOGE", "10", time_in_force=v)
            ),
            id="order_sell_crypto_by_quantity",
        ),
        pytest.param(
            with_time_in_force(
                lambda c, v: c.order_buy_crypto_by_price("DOGE", "1", time_in_force=v)
            ),
            id="order_buy_crypto_by_price",
        ),
        pytest.param(
            with_time_in_force(
                lambda c, v: c.order_sell_crypto_by_price("DOGE", "1", time_in_force=v)
            ),
            id="order_sell_crypto_by_price",
        ),
        *(
            pytest.param(
                with_time_in_force(
                    lambda c, v, s=side, a=amount_in: c.order_crypto(
                        "DOGE", "1", s, amount_in=a, time_in_force=v
                    )
                ),
                id=f"order_crypto-{side}-{amount_in}",
            )
            for side in ("buy", "sell")
            for amount_in in ("quantity", "price")
        ),
    ],
)
def test_a_market_order_sends_gtc_in_any_case_or_spacing_as_gtc(
    client: Client, http: HttpMock, call: Callable[[Client, str], object], time_in_force: str
):
    register_order_reads(http, quote=order_quote())
    http.post(ORDERS_URL, json=order_reply())

    call(client, time_in_force)

    body = posted_body(http)
    assert (body["type"], body["time_in_force"]) == ("market", "gtc")


# By-dollar quantities, rounded up at the reference price, buys and sells alike


@pytest.mark.parametrize(
    ("side", "reference"),
    [("buy", QUOTE_PRICE), ("sell", "0.055555")],
    ids=["buy-at-the-ask-as-read", "sell-at-the-bid-rounded-down"],
)
def test_a_market_by_dollar_quantity_holds_both_bounds(
    client: Client, http: HttpMock, side: str, reference: str
):
    register_order_reads(http, quote=order_quote())
    http.post(ORDERS_URL, json=order_reply())
    amount = Decimal(1)

    client.order_crypto("DOGE", "1", side, amount_in="price")

    body = posted_body(http)
    quantity, price, quoted = (
        Decimal(body["quantity"]),
        Decimal(body["price"]),
        Decimal(QUOTE_PRICE),
    )
    # The price sent carries the collar, so the quantity isn't sized from it.
    assert price != quoted
    assert price != Decimal(reference)
    assert quantity * quoted >= amount
    assert quantity * Decimal(reference) >= amount > (quantity - STEP) * Decimal(reference)
    assert quantity % STEP == 0
    assert body["quantity"] == "18.1"


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_a_limit_by_dollar_quantity_is_measured_at_the_limit_price(
    client: Client, http: HttpMock, side: str
):
    register_order_reads(http)
    http.post(ORDERS_URL, json=order_reply())
    amount, limit = Decimal(1), Decimal("0.07")

    client.order_crypto("DOGE", amount, side, amount_in="price", limit_price=limit)

    quantity = Decimal(posted_body(http)["quantity"])
    # 1 / 0.07 is 14.28...: 143 steps of 0.1.
    assert quantity == Decimal("14.3")
    assert quantity * limit >= amount > (quantity - STEP) * limit
    assert ("GET", quote_url(DOGE_PAIR_ID)) not in sent_requests(http)


@pytest.mark.parametrize(
    ("side", "quoted", "amount", "price", "reference"),
    [
        # At the ask as read, 1 / 0.0499995 is 20.0002, 200.002 steps of 0.1, so 201; at the
        # ask rounded up, 0.05, 200, and at the collared price, 0.050499, 199.
        ("buy", "0.0499995", "1", "0.050499", "0.0499995"),
        # At the bid rounded down, 0.05, 1.00001 / 0.05 is 20.0002, 200.002 steps of 0.1, so
        # 201; at the bid as read, 200, and at the collared price, 0.047501, 211.
        ("sell", "0.0500009", "1.00001", "0.047501", "0.05"),
    ],
    ids=["buy-at-the-ask-as-read", "sell-at-the-bid-rounded-down"],
)
def test_the_reference_price_decides_the_step_count(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    side: str,
    quoted: str,
    amount: str,
    price: str,
    reference: str,
):
    register_order_reads(http, quote=order_quote(ask_price=quoted, bid_price=quoted))
    http.post(ORDERS_URL, json=order_reply())

    client.order_crypto("DOGE", amount, side, amount_in="price")

    body = posted_body(http)
    assert (body["price"], body["quantity"]) == (price, "20.1")
    quantity = Decimal(body["quantity"])
    assert quantity * Decimal(reference) >= Decimal(amount) > (quantity - STEP) * Decimal(reference)


# An amount that divides exactly gives exactly that many steps, not one more


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            on_client(lambda c: c.order_buy_crypto_limit_by_price("DOGE", "1", "0.05")),
            id="limit-buy",
        ),
        pytest.param(
            on_client(lambda c: c.order_sell_crypto_limit_by_price("DOGE", "1", "0.05")),
            id="limit-sell",
        ),
    ],
)
def test_an_exact_division_gives_exactly_that_many_steps(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    register_order_reads(http)
    http.post(ORDERS_URL, json=order_reply())

    call(client)

    assert posted_body(http)["quantity"] == "20"


def test_an_exact_market_division_gives_exactly_that_many_steps(client: Client, http: HttpMock):
    register_order_reads(http, quote=order_quote(ask_price="0.05"))
    http.post(ORDERS_URL, json=order_reply())

    client.order_buy_crypto_by_price("DOGE", "1")

    body = posted_body(http)
    # The price sent is the ask with the collar; the quantity is sized from the ask.
    assert (body["price"], body["quantity"]) == ("0.0505", "20")


# An over-held by-dollar sell is sent as computed; Robinhood's rejection raises


def test_an_over_held_by_dollar_sell_is_sent_and_its_rejection_raises(
    client: Client, http: HttpMock
):
    rejection = {"detail": "synthetic: not enough held"}
    register_order_reads(http, quote=order_quote())
    http.post(ORDERS_URL, status=400, json=rejection)

    with pytest.raises(RequestRefusedError) as caught:
        client.order_sell_crypto_by_price("DOGE", "1")

    assert (caught.value.status, caught.value.body) == (400, rejection)
    assert posted_body(http)["quantity"] == "18.1"
    assert HOLDINGS_URL not in {url for _, url in sent_requests(http)}
