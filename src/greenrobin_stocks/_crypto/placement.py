"""The crypto order placement routine and its parts, shared by every order method.

:func:`place_order` sends, in this order and each only if no refusal stopped it: the crypto account
read, the currency pairs read, the quote read for the one pair quoted in USD the symbol names
(market orders only) and one POST of the order. Every part is its own function: the checks in
``order_checks``, the price and quantity computation, the body and the POST. The package
docstring states what no part does; the POST the request path resends after a 401 carries the
same body and so the same ``ref_id``: the one the caller gave, or one drawn by the method's
``_orders.ids.check_ref_id`` before any request.
No part swallows a request's exception: a failure of the POST that ``noting_outcome`` notes
propagates with a note that the order may have been placed, naming its ``ref_id``.
``orders.order_of_reply``, which reads the reply, turns one it can't read, or one with no order
id, into a request failure, because Robinhood may have acted on the POST; its message ends with
that outcome and ``ref_id``. Each such error holds the ``ref_id`` as its ``ref_id`` too.
"""

from decimal import Decimal, localcontext
from typing import Final, Literal

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto.arithmetic import shortest
from greenrobin_stocks._crypto.models import CryptoOrder
from greenrobin_stocks._crypto.order_checks import (
    TIME_IN_FORCE,
    LimitOrderSpec,
    MarketOrderSpec,
    OrderSpec,
    PairTerms,
    Side,
    account_id_of,
    check_on_increment,
    pair_terms,
    quote_price,
)
from greenrobin_stocks._crypto.order_errors import (
    BID_PRICE,
    ROUNDS_TO_ZERO,
    UnusableCryptoDataError,
)
from greenrobin_stocks._crypto.orders import ORDERS_URL, order_of_reply
from greenrobin_stocks._crypto.reads import read_account, read_order_pair, read_quote_by_id
from greenrobin_stocks._inputs.numeric_input import plain_decimal
from greenrobin_stocks._orders.increments import (
    by_dollar_quantity,
    round_down,
    round_up,
    sized_context,
)
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._request.entries import PLACED_OUTCOME, Answer, post_with_ref_id


def check_quantity_step(spec: OrderSpec, terms: PairTerms) -> None:
    """Refuse a caller's quantity off the pair's quantity step; never round it.

    A dollar amount isn't checked: only the quantity computed from it is sent.

    Raises:
        ValueError: The quantity isn't a multiple of the quantity step.
    """
    if spec.amount_in == "quantity":
        check_on_increment(
            spec.amount, terms.quantity_step, name=spec.amount_name, label="quantity step"
        )


BUY_COLLAR: Final = Decimal("1.01")
"""The factor on the ask a market buy's price is: the 1% collar Robinhood documents."""

SELL_COLLAR: Final = Decimal("0.95")
"""The factor on the bid a market sell's price is: the 5% collar Robinhood documents."""


def collared_price(side: Side, quote_value: Decimal, increment: Decimal) -> Decimal:
    """Return the price a market order sends: the quote with Robinhood's collar, on the increment.

    Robinhood holds a crypto market order to the price it is sent with, and refuses one whose
    price the market has passed, so a price at the bare quote fails on any move against it.
    Robinhood's own app sends the collar Robinhood documents instead: the ask plus 1% for a buy,
    the bid less 5% for a sell. The collared price is rounded toward the quote, a buy down and a
    sell up, so it never goes past the collar. It never goes past the quote either: where the
    increment has no price between the quote and its collar, the price is the quote rounded away
    from it, a buy's up and a sell's down, which can be zero for a sell.

    Args:
        side: The order's side.
        quote_value: The ask (buy) or bid (sell) as read, greater than zero.
        increment: The pair's price increment, greater than zero.

    Returns:
        The price, a whole multiple of ``increment``.

    >>> collared_price("buy", Decimal("45704.24"), Decimal("0.01"))
    Decimal('46161.28')
    >>> collared_price("sell", Decimal("44837.68"), Decimal("0.01"))
    Decimal('42595.80')
    """
    factor = BUY_COLLAR if side == "buy" else SELL_COLLAR
    with localcontext(sized_context(quote_value, factor)):
        collared = quote_value * factor
    if side == "buy":
        return max(round_down(collared, increment), round_up(quote_value, increment))
    return min(round_up(collared, increment), round_down(quote_value, increment))


def market_price(side: Side, symbol: str, terms: PairTerms, quote_value: Decimal) -> Decimal:
    """Return a market order's price: :func:`collared_price` on the pair's price increment.

    Args:
        side: The order's side.
        symbol: The symbol as the caller gave it, named by the error.
        terms: The pair's checked terms.
        quote_value: The ask (buy) or bid (sell) as read.

    Raises:
        UnusableCryptoDataError: A market sell's price is zero: its bid rounds down to zero.
    """
    price = collared_price(side, quote_value, terms.price_increment)
    if not price:
        raise UnusableCryptoDataError(
            symbol=symbol,
            crypto_id=terms.pair_id,
            field=BID_PRICE,
            reason=ROUNDS_TO_ZERO,
        )
    return price


def quantity_sent(spec: OrderSpec, terms: PairTerms, reference: Decimal) -> Decimal:
    """Return the quantity sent: the caller's, or the by-dollar quantity.

    A by-dollar quantity is the amount at the reference price, rounded up to the quantity
    step.

    Args:
        spec: The checked order.
        terms: The pair's checked terms.
        reference: The price a dollar amount is divided by: the limit price for a limit
            order, the ask as read for a market buy, and the bid rounded down to the price
            increment for a market sell. A market order's collared price is never the
            reference.
    """
    if spec.amount_in == "quantity":
        return spec.amount
    return by_dollar_quantity(spec.amount, reference, terms.quantity_step)


def order_body(  # noqa: PLR0913 -- the body's keys, each passed by name
    *,
    account_id: str,
    pair_id: str,
    price: str,
    quantity: str,
    side: Side,
    order_type: Literal["market", "limit"],
    ref_id: str,
) -> dict[str, JSONValue]:
    """Return the order's JSON body, carrying ``ref_id``.

    Its time in force is ``TIME_IN_FORCE``, the only one ``check_order`` accepts.
    """
    return {
        "account_id": account_id,
        "currency_pair_id": pair_id,
        "price": price,
        "quantity": quantity,
        "ref_id": ref_id,
        "side": side,
        "time_in_force": TIME_IN_FORCE,
        "type": order_type,
    }


def post_order(state: ClientState, body: dict[str, JSONValue], ref_id: str) -> Routine[CryptoOrder]:
    """POST the order, whose body carries ``ref_id``, and read Robinhood's reply.

    Returns:
        The order as Robinhood answered it.

    Raises:
        RequestFailedError: The POST failed. A failure that ``noting_outcome`` notes carries
            ``_request.entries``' ``PLACED_OUTCOME`` with ``ref_id`` as its note, and
            ``ref_id`` as its ``ref_id``.
        UnexpectedResponseError: The reply has no body, can't be read as an order, or has no
            order id; Robinhood may have placed it, and ``body`` holds the reply. Its message
            ends with that outcome and ``ref_id``, which its ``ref_id`` holds. It is a
            ``RequestFailedError``, so the order methods' advice for one applies: read the
            open orders and the recent order history before placing it again.
    """

    def read(answer: Answer, outcome: str) -> CryptoOrder:
        return order_of_reply(answer, url=ORDERS_URL, outcome=outcome)

    return (
        yield from post_with_ref_id(
            state, ORDERS_URL, json=body, ref_id=ref_id, outcome=PLACED_OUTCOME, reader=read
        )
    )


def place_order(
    state: ClientState, spec: MarketOrderSpec | LimitOrderSpec, ref_id: str
) -> Routine[CryptoOrder]:
    """Place one checked crypto order: read the account, pair and (market) quote, then POST.

    Args:
        state: The client's state.
        spec: The order as ``check_order`` returned it; its kind decides market or limit.
        ref_id: The ``ref_id`` the POST carries, as ``_orders.ids.check_ref_id`` resolved it.

    Returns:
        Robinhood's reply as a ``CryptoOrder``.
    """
    account = yield from read_account(state)
    account_id = account_id_of(account, spec.symbol)
    pair = yield from read_order_pair(state, spec.code, symbol=spec.symbol)
    terms = pair_terms(pair, spec.symbol)
    if isinstance(spec, LimitOrderSpec):
        check_on_increment(
            spec.limit_price, terms.price_increment, name="limit_price", label="price increment"
        )
        check_quantity_step(spec, terms)
        order_type = "limit"
        # A caller's price keeps its digits, trailing zeros included.
        written_price = plain_decimal(spec.limit_price)
        reference = spec.limit_price
    else:
        check_quantity_step(spec, terms)
        quote = yield from read_quote_by_id(state, terms.pair_id)
        quote_value = quote_price(quote, side=spec.side, symbol=spec.symbol, pair_id=terms.pair_id)
        price = market_price(spec.side, spec.symbol, terms, quote_value)
        order_type = "market"
        # A computed price carries the increment's places: its shortest form is the same number.
        written_price = plain_decimal(shortest(price))
        reference = (
            quote_value if spec.side == "buy" else round_down(quote_value, terms.price_increment)
        )
    body = order_body(
        account_id=account_id,
        pair_id=terms.pair_id,
        price=written_price,
        quantity=_written_quantity(quantity_sent(spec, terms, reference), spec),
        side=spec.side,
        order_type=order_type,
        ref_id=ref_id,
    )
    return (yield from post_order(state, body, ref_id))


def _written_quantity(quantity: Decimal, spec: OrderSpec) -> str:
    # A caller's quantity keeps its digits; a computed one goes in its shortest form.
    if spec.amount_in != "price":
        return plain_decimal(quantity)
    try:
        return plain_decimal(shortest(quantity))
    except ValueError as error:
        # A by-dollar quantity is a whole number of steps, so it has no more decimal places
        # than the step, which pair_terms found writable: only its whole part can be too long.
        msg = (
            f"{spec.amount_name} is too large for this price: the quantity it buys is too "
            "long to send"
        )
        raise ValueError(msg) from error
