"""Pair increments and quotes (#70, #44): caller values exact or refused, never rounded.

A caller's limit price and quantity go out as written, or are refused when off the pair's
increment, after the account and pairs reads and before any quote or order request. A pair
or quote that can't price the order is refused before the POST; a market price is the quote
with Robinhood's collar, on the price increment, rounded toward the quote but never past it.
"""

import decimal
from collections.abc import Callable
from decimal import ROUND_CEILING, ROUND_DOWN, Context, Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    GreenrobinStocksError,
    UnreadableFieldError,
    UnusableCryptoDataError,
)
from greenrobin_stocks._crypto.order_errors import TOO_LONG_TO_WRITE
from greenrobin_stocks._crypto.placement import collared_price
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNTS_URL,
    BRANCHES,
    DOGE_PAIR_ID,
    ORDERS_URL,
    PAIRS_URL,
    UNREADABLE_OTHER_PAIRS,
    Branch,
    assert_not_logged_instead,
    on_client,
    order_pair,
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
from tests.support import REMOVED

pytestmark = pytest.mark.unit

READS = [("GET", ACCOUNTS_URL), ("GET", PAIRS_URL)]
QUOTED = [*READS, ("GET", quote_url(DOGE_PAIR_ID))]


def place(http: HttpMock, call: Callable[[], object], *, quote: Any = None) -> dict[str, Any]:
    register_order_reads(http, quote=quote)
    http.post(ORDERS_URL, json=order_reply())
    call()
    return posted_body(http)


# A caller's price and quantity go out exactly as given, trailing zeros kept


@pytest.mark.parametrize(
    ("limit_price", "quantity", "sent"),
    [
        ("0.010000", "10.0", ("0.010000", "10.0")),
        (Decimal("0.0100"), Decimal("10.00"), ("0.0100", "10.00")),
        ("0.5", 3, ("0.5", "3")),
        (1, "0.1", ("1", "0.1")),
        ("1E-2", "1E+1", ("0.01", "10")),
    ],
    ids=["strings", "decimals", "int-quantity", "int-price", "exponents"],
)
def test_a_limit_order_sends_the_callers_values_as_given(
    client: Client, http: HttpMock, limit_price: Any, quantity: Any, sent: tuple[str, str]
):
    body = place(http, lambda: client.order_buy_crypto_limit("DOGE", quantity, limit_price))

    assert (body["price"], body["quantity"], body["type"]) == (*sent, "limit")


def test_a_market_order_sends_the_callers_quantity_as_given(client: Client, http: HttpMock):
    body = place(
        http, lambda: client.order_sell_crypto_by_quantity("DOGE", "10.00"), quote=order_quote()
    )

    assert body["quantity"] == "10.00"


# A limit price off the price increment is refused, never rounded


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            on_client(lambda c: c.order_buy_crypto_limit("DOGE", "10", "0.0100005")), id="limit"
        ),
        pytest.param(
            on_client(lambda c: c.order_sell_crypto_limit_by_price("DOGE", "1", "0.0100005")),
            id="limit_by_price",
        ),
        pytest.param(
            on_client(lambda c: c.order_crypto("DOGE", "10", "buy", limit_price="0.0100005")),
            id="order_crypto",
        ),
    ],
)
def test_a_limit_price_off_the_increment_is_refused(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
):
    watch_logs(caplog)
    register_order_reads(http)

    with pytest.raises(
        ValueError,
        match=r"^limit_price 0\.0100005 is not a whole multiple of the pair's price increment "
        r"0\.000001; it is not rounded$",
    ):
        call(client)

    assert sent_requests(http) == READS
    assert_not_logged_instead(caplog)


# A quantity off the step is refused, in a limit and a market branch


@pytest.mark.parametrize(
    ("call", "name"),
    [
        pytest.param(
            on_client(lambda c: c.order_buy_crypto_limit("DOGE", "1.05", "0.01")),
            "quantity",
            id="limit",
        ),
        pytest.param(
            on_client(lambda c: c.order_sell_crypto_by_quantity("DOGE", "1.05")),
            "quantity",
            id="market",
        ),
        pytest.param(
            on_client(lambda c: c.order_crypto("DOGE", "1.05", "buy")),
            "quantity_or_price",
            id="order_crypto-market",
        ),
        pytest.param(
            on_client(lambda c: c.order_crypto("DOGE", "1.05", "sell", limit_price="0.01")),
            "quantity_or_price",
            id="order_crypto-limit",
        ),
    ],
)
def test_a_quantity_off_the_step_is_refused(
    client: Client, http: HttpMock, call: Callable[[Client], object], name: str
):
    register_order_reads(http)

    with pytest.raises(
        ValueError,
        match=rf"^{name} 1\.05 is not a whole multiple of the pair's quantity step 0\.1; "
        r"it is not rounded$",
    ):
        call(client)

    assert sent_requests(http) == READS


def test_a_dollar_amount_is_not_held_to_any_increment(client: Client, http: HttpMock):
    body = place(http, lambda: client.order_buy_crypto_limit_by_price("DOGE", "1.0000001", "0.05"))

    assert body["quantity"] == "20.1"


# A dollar amount whose quantity is too long to write is refused by name, with no order sent

# An amount just under the amount check's digit limit (``_MAX_DIGITS``), so a sub-$1 price
# pushes the quantity it buys past that limit.
HUGE = "9" * 99


@pytest.mark.parametrize(
    ("call", "name", "market"),
    [
        pytest.param(
            on_client(lambda c: c.order_buy_crypto_limit_by_price("DOGE", HUGE, "0.05")),
            "amount_in_dollars",
            False,
            id="limit",
        ),
        pytest.param(
            on_client(lambda c: c.order_sell_crypto_by_price("DOGE", HUGE)),
            "amount_in_dollars",
            True,
            id="market",
        ),
        pytest.param(
            on_client(lambda c: c.order_crypto("DOGE", HUGE, "buy", amount_in="price")),
            "quantity_or_price",
            True,
            id="order_crypto",
        ),
    ],
)
def test_a_dollar_amount_too_large_to_size_is_refused_by_name(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
    name: str,
    market: bool,
):
    watch_logs(caplog)
    register_order_reads(http, quote=order_quote() if market else None)

    with pytest.raises(ValueError, match=rf"^{name} is too large for this price: "):
        call(client)

    assert sent_requests(http) == (QUOTED if market else READS)
    assert_not_logged_instead(caplog)


# A pair increment too long to write is Robinhood's data, refused before any quote or order

# More places than the digit limit (``_MAX_DIGITS``) allows after the decimal point.
TOO_MANY_PLACES = "3E-101"


@pytest.mark.parametrize(
    ("field", "call"),
    [
        pytest.param(
            "min_order_quantity_increment",
            on_client(lambda c: c.order_buy_crypto_limit_by_price("DOGE", "1", "0.03")),
            id="step-limit-by-dollar",
        ),
        pytest.param(
            "min_order_quantity_increment",
            on_client(lambda c: c.order_sell_crypto_by_price("DOGE", "1")),
            id="step-market-by-dollar",
        ),
        pytest.param(
            "min_order_price_increment",
            on_client(lambda c: c.order_buy_crypto_by_quantity("DOGE", "10")),
            id="increment-market",
        ),
        pytest.param(
            "min_order_price_increment",
            on_client(lambda c: c.order_buy_crypto_limit("DOGE", "10", "0.013")),
            id="increment-limit-off-it",
        ),
        pytest.param(
            "min_order_price_increment",
            on_client(lambda c: c.order_buy_crypto_limit("DOGE", "10", "0.03")),
            id="increment-limit-on-it",
        ),
    ],
)
def test_a_pair_increment_with_too_many_places_is_unusable_data(
    client: Client, http: HttpMock, field: str, call: Callable[[Client], object]
):
    register_order_reads(http, pairs=pairs_page(order_pair(**{field: TOO_MANY_PLACES})))

    with pytest.raises(UnusableCryptoDataError) as caught:
        call(client)

    error = caught.value
    assert (error.symbol, error.crypto_id, error.field, error.reason) == (
        "DOGE",
        DOGE_PAIR_ID,
        f"CryptoCurrencyPair.{field}",
        TOO_LONG_TO_WRITE,
    )
    assert not isinstance(error, ValueError)
    assert sent_requests(http) == READS


@pytest.mark.parametrize("field", ["min_order_price_increment", "min_order_quantity_increment"])
def test_a_pair_increment_with_too_long_a_whole_part_is_unusable_data(
    client: Client, http: HttpMock, field: str
):
    # One more digit before the decimal point than the digit limit (``_MAX_DIGITS``) allows.
    register_order_reads(http, pairs=pairs_page(order_pair(**{field: "1E+100"})))

    with pytest.raises(UnusableCryptoDataError) as caught:
        client.order_sell_crypto_by_price("DOGE", "1")

    assert (caught.value.field, caught.value.reason) == (
        f"CryptoCurrencyPair.{field}",
        TOO_LONG_TO_WRITE,
    )
    assert sent_requests(http) == READS


def test_an_increment_long_only_in_trailing_zeros_places_the_order(client: Client, http: HttpMock):
    # Past the digit limit (``_MAX_DIGITS``) as written, but short once the zeros are dropped.
    pair = order_pair(
        min_order_price_increment="0.01" + "0" * 120,
        min_order_quantity_increment="0.1" + "0" * 120,
    )
    register_order_reads(http, pairs=pairs_page(pair))
    http.post(ORDERS_URL, json=order_reply())

    client.order_buy_crypto_limit_by_price("DOGE", "1", "0.05")

    assert (posted_body(http)["price"], posted_body(http)["quantity"]) == ("0.05", "20")


# A pair whose id or increments can't be used is refused before any quote


PAIR_DEFECTS = [
    pytest.param(("id", REMOVED, None), id="id-absent"),
    pytest.param(("id", "", None), id="id-empty"),
    *(
        pytest.param((field, value, DOGE_PAIR_ID), id=f"{field}-{label}")
        for field in ("min_order_price_increment", "min_order_quantity_increment")
        for label, value in (
            ("absent", REMOVED),
            ("null", None),
            ("zero", "0"),
            ("negative", "-0.000001"),
        )
    ),
]


@pytest.mark.parametrize("defect", PAIR_DEFECTS)
@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            on_client(lambda c: c.order_buy_crypto_limit("DOGE", "10", "0.01")), id="limit"
        ),
        pytest.param(on_client(lambda c: c.order_sell_crypto_by_price("DOGE", "1")), id="market"),
    ],
)
def test_an_unusable_pair_is_refused_before_any_quote(
    client: Client,
    http: HttpMock,
    call: Callable[[Client], object],
    defect: tuple[str, Any, str | None],
):
    field, value, pair_id = defect
    register_order_reads(http, pairs=pairs_page(order_pair(**{field: value})))

    with pytest.raises(UnusableCryptoDataError) as caught:
        call(client)

    error = caught.value
    assert (error.symbol, error.crypto_id, error.field) == (
        "DOGE",
        pair_id,
        f"CryptoCurrencyPair.{field}",
    )
    assert error.reason == ("is absent" if field == "id" else "is absent, zero or negative")
    assert not isinstance(error, ValueError)
    assert sent_requests(http) == READS


def test_the_pair_id_is_checked_before_the_increments(client: Client, http: HttpMock):
    broken = order_pair(id=REMOVED, min_order_price_increment="0")
    register_order_reads(http, pairs=pairs_page(broken))

    with pytest.raises(UnusableCryptoDataError, match=r"CryptoCurrencyPair\.id is absent"):
        client.order_buy_crypto_limit("DOGE", "10", "0.01")


# The order builds only its own pair: another pair's other fields don't stop it, and its own
# pair a field can't read, or any pair's malformed asset code, raises before any quote or order


@pytest.mark.parametrize("branch", BRANCHES)
def test_another_pair_a_field_can_t_read_doesn_t_stop_an_order(
    client: Client, http: HttpMock, branch: Branch
):
    # One of the shared unreadable listings; the pair lookup's own tests run every one.
    other = UNREADABLE_OTHER_PAIRS[0].values[0]
    register_order_reads(
        http,
        pairs=page(other, order_pair()),
        quote=order_quote() if branch.market else None,
    )
    http.post(ORDERS_URL, json=order_reply())

    branch.call(client)

    assert sent_requests(http) == [*(QUOTED if branch.market else READS), ("POST", ORDERS_URL)]
    assert posted_body(http)["currency_pair_id"] == DOGE_PAIR_ID


ORDER_CALLS: list[Any] = [
    pytest.param(on_client(lambda c: c.order_buy_crypto_limit("DOGE", "10", "0.01")), id="limit"),
    pytest.param(on_client(lambda c: c.order_sell_crypto_by_price("DOGE", "1")), id="market"),
]


@pytest.mark.parametrize("call", ORDER_CALLS)
def test_the_order_s_own_pair_a_field_can_t_read_raises_before_any_quote(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
):
    watch_logs(caplog)
    register_order_reads(http, pairs=page(order_pair(min_order_size="not a number")))

    with pytest.raises(UnreadableFieldError, match=r"^CryptoCurrencyPair\.min_order_size: "):
        call(client)

    assert sent_requests(http) == READS
    assert_not_logged_instead(caplog)


@pytest.mark.parametrize("call", ORDER_CALLS)
@pytest.mark.parametrize(
    ("other", "message"),
    [
        pytest.param(*case.values[:2], id=case.id)
        for case in UNREADABLE_OTHER_PAIRS
        if "code" in case.values[2]
    ],
)
def test_another_pair_s_malformed_asset_code_raises_before_any_quote(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    call: Callable[[Client], object],
    other: Any,
    message: str,
):
    watch_logs(caplog)
    register_order_reads(http, pairs=page(order_pair(), other))

    with pytest.raises(UnreadableFieldError, match=message):
        call(client)

    assert sent_requests(http) == READS
    assert_not_logged_instead(caplog)


# A market price is the quote with Robinhood's collar, on the price increment: a buy's ask
# plus 1% rounded down, a sell's bid less 5% rounded up, never past the quote


@pytest.mark.parametrize(
    ("side", "quoted", "sent"),
    [
        # 0.05555555 * 1.01 = 0.0561111055
        ("buy", "0.05555555", "0.056111"),
        # 0.05 * 1.01 = 0.0505, on the increment
        ("buy", "0.05", "0.0505"),
        # 0.055556 * 1.01 = 0.05611156, the quote written with 18 places as Robinhood does
        ("buy", "0.055556000000000000", "0.056111"),
        # 0.0000501 * 1.01 = 0.000050601 rounds down to 0.00005, under the ask: the ask
        # rounded up instead
        ("buy", "0.0000501", "0.000051"),
        # 0.0000005 * 1.01 rounds down to zero: the ask rounded up instead
        ("buy", "0.0000005", "0.000001"),
        # 0.05555555 * 0.95 = 0.0527777725
        ("sell", "0.05555555", "0.052778"),
        # 0.06 * 0.95 = 0.057, on the increment
        ("sell", "0.06", "0.057"),
        # 0.0000159 * 0.95 = 0.000015105 rounds up to 0.000016, over the bid: the bid rounded
        # down instead
        ("sell", "0.0000159", "0.000015"),
    ],
    ids=[
        "buy-off",
        "buy-on",
        "buy-18-places",
        "buy-no-step-in-the-collar",
        "buy-collar-rounds-to-zero",
        "sell-off",
        "sell-on",
        "sell-no-step-in-the-collar",
    ],
)
def test_a_market_price_is_the_collared_quote_on_the_increment(
    client: Client, http: HttpMock, side: str, quoted: str, sent: str
):
    quote = order_quote(ask_price=quoted, bid_price=quoted)

    body = place(http, lambda: client.order_crypto("DOGE", "10", side), quote=quote)

    assert (body["price"], body["type"], body["side"]) == (sent, "market", side)
    assert sent_requests(http) == [*QUOTED, ("POST", ORDERS_URL)]


@pytest.mark.parametrize(
    ("side", "quoted", "sent"),
    [
        # 45704.24 * 1.01 = 46161.2824
        ("buy", "45704.24", "46161.28"),
        # 45704.245 * 1.01 = 46161.28745: rounded down, not to the nearest cent
        ("buy", "45704.245", "46161.28"),
        # 44837.68 * 0.95 = 42595.796
        ("sell", "44837.68", "42595.8"),
        # 44837.6 * 0.95 = 42595.72, on the increment
        ("sell", "44837.6", "42595.72"),
        # 44837.601 * 0.95 = 42595.72095: rounded up, not to the nearest cent
        ("sell", "44837.601", "42595.73"),
    ],
    ids=["buy-off", "buy-half-cent", "sell-off", "sell-on", "sell-rounds-up"],
)
def test_a_market_price_on_a_cent_increment(
    client: Client, http: HttpMock, side: str, quoted: str, sent: str
):
    register_order_reads(
        http,
        pairs=pairs_page(order_pair(min_order_price_increment="0.01")),
        quote=order_quote(ask_price=quoted, bid_price=quoted),
    )
    http.post(ORDERS_URL, json=order_reply())

    client.order_crypto("DOGE", "10", side)

    assert posted_body(http)["price"] == sent


def test_a_market_buy_reads_the_ask_and_a_sell_the_bid(client: Client, http: HttpMock):
    quote = order_quote(ask_price="0.07", bid_price="0.03")

    buy = place(http, lambda: client.order_buy_crypto_by_quantity("DOGE", "10"), quote=quote)
    http.reset()
    sell = place(http, lambda: client.order_sell_crypto_by_quantity("DOGE", "10"), quote=quote)

    assert (buy["price"], sell["price"]) == ("0.0707", "0.0285")


@pytest.mark.parametrize(
    "context",
    [Context(prec=3, rounding=ROUND_DOWN), Context(prec=3, rounding=ROUND_CEILING, traps=[])],
    ids=["prec3-down", "prec3-untrapped"],
)
def test_a_collared_price_ignores_the_callers_context(context: Context) -> None:
    increment = Decimal("0.000001")

    with decimal.localcontext(context):
        buy = collared_price("buy", Decimal("0.05555555"), increment)
        sell = collared_price("sell", Decimal("0.05555555"), increment)

    assert (buy, sell) == (Decimal("0.056111"), Decimal("0.052778"))


# A quote price that is absent, zero, negative or too long to write sends no order


@pytest.mark.parametrize(
    "value", [REMOVED, None, "", "0", "-0.01"], ids=["absent", "null", "empty", "zero", "negative"]
)
@pytest.mark.parametrize(
    ("call", "field"),
    [
        pytest.param(
            on_client(lambda c: c.order_buy_crypto_by_quantity("DOGE", "10")), "ask_price", id="buy"
        ),
        pytest.param(
            on_client(lambda c: c.order_buy_crypto_by_price("DOGE", "1")),
            "ask_price",
            id="buy-by-price",
        ),
        pytest.param(
            on_client(lambda c: c.order_sell_crypto_by_quantity("DOGE", "10")),
            "bid_price",
            id="sell",
        ),
        pytest.param(
            on_client(lambda c: c.order_sell_crypto_by_price("DOGE", "1")),
            "bid_price",
            id="sell-by-price",
        ),
    ],
)
def test_an_unusable_quote_sends_no_order(
    client: Client, http: HttpMock, call: Callable[[Client], object], field: str, value: Any
):
    register_order_reads(http, quote=order_quote(**{field: value}))

    with pytest.raises(UnusableCryptoDataError) as caught:
        call(client)

    error = caught.value
    assert (error.crypto_id, error.field) == (DOGE_PAIR_ID, f"CryptoQuote.{field}")
    assert isinstance(error, GreenrobinStocksError)
    assert not isinstance(error, (ValueError, ZeroDivisionError))
    assert sent_requests(http) == QUOTED


@pytest.mark.parametrize("value", ["1E+100", TOO_MANY_PLACES], ids=["whole-part", "places"])
@pytest.mark.parametrize(
    ("call", "field"),
    [
        pytest.param(
            on_client(lambda c: c.order_buy_crypto_by_quantity("DOGE", "10")), "ask_price", id="buy"
        ),
        pytest.param(
            on_client(lambda c: c.order_buy_crypto_by_price("DOGE", "1")),
            "ask_price",
            id="buy-by-price",
        ),
        pytest.param(
            on_client(lambda c: c.order_sell_crypto_by_quantity("DOGE", "10")),
            "bid_price",
            id="sell",
        ),
        pytest.param(
            on_client(lambda c: c.order_sell_crypto_by_price("DOGE", "1")),
            "bid_price",
            id="sell-by-price",
        ),
    ],
)
def test_a_quote_price_too_long_to_write_is_unusable_data(
    client: Client, http: HttpMock, call: Callable[[Client], object], field: str, value: str
):
    register_order_reads(http, quote=order_quote(**{field: value}))

    with pytest.raises(UnusableCryptoDataError) as caught:
        call(client)

    error = caught.value
    assert (error.crypto_id, error.field, error.reason) == (
        DOGE_PAIR_ID,
        f"CryptoQuote.{field}",
        TOO_LONG_TO_WRITE,
    )
    assert sent_requests(http) == QUOTED


def test_a_buy_ignores_an_unusable_bid(client: Client, http: HttpMock):
    body = place(
        http,
        lambda: client.order_buy_crypto_by_quantity("DOGE", "10"),
        quote=order_quote(bid_price="0"),
    )

    assert body["price"] == "0.056111"


# A bid that rounds down to zero is refused like a zero quote


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            on_client(lambda c: c.order_sell_crypto_by_quantity("DOGE", "10")), id="by_quantity"
        ),
        pytest.param(on_client(lambda c: c.order_sell_crypto_by_price("DOGE", "1")), id="by_price"),
    ],
)
def test_a_bid_below_one_increment_is_refused(
    client: Client, http: HttpMock, call: Callable[[Client], object]
):
    register_order_reads(http, quote=order_quote(bid_price="0.0000005"))

    with pytest.raises(UnusableCryptoDataError) as caught:
        call(client)

    assert caught.value.args == (
        "cannot place a crypto order for 'DOGE': CryptoQuote.bid_price rounds down to zero "
        f"at the pair's price increment (pair {DOGE_PAIR_ID})",
    )
    assert sent_requests(http) == QUOTED
