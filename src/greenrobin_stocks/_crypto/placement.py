"""The crypto order placement routine and its parts, shared by every order method.

:func:`place_order` sends, in this order and each only if no refusal stopped it: the crypto account
read, the currency pairs read, the quote read for the pair (market orders only) and one POST of the
order. Every part is its own function: the checks in ``order_checks``, the price and quantity
computation, the body and the POST. The package docstring states what no part does; the POST
the request path resends after a 401 carries the same body and so the same ``ref_id``.
No part swallows a request's exception: a failure of the POST that ``noting_outcome`` notes
propagates with a note that the order may have been placed.
``orders.order_of_reply``, which reads the reply, turns one it can't read, or one with no order
id, into a request failure, because Robinhood may have acted on the POST.
"""

import uuid
from decimal import Decimal
from typing import Literal

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto.arithmetic import (
    by_dollar_quantity,
    round_down,
    round_up,
    shortest,
)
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
from greenrobin_stocks._crypto.order_errors import ROUNDS_TO_ZERO, UnusableCryptoDataError
from greenrobin_stocks._crypto.orders import ORDERS_URL, order_of_reply
from greenrobin_stocks._crypto.reads import read_account, read_pair_by_symbol, read_quote_by_id
from greenrobin_stocks._inputs.numeric_input import plain_decimal
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._request.entries import PLACED_OUTCOME, post_noting_outcome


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


def market_price(side: Side, symbol: str, terms: PairTerms, quote_value: Decimal) -> Decimal:
    """Return a market order's price: the quote rounded to the pair's price increment.

    A market buy sends the ask rounded up to the price increment and a market sell the bid
    rounded down, so the price sent never makes the order stricter than the quote.

    Args:
        side: The order's side.
        symbol: The symbol as the caller gave it, named by the error.
        terms: The pair's checked terms.
        quote_value: The ask (buy) or bid (sell) as read.

    Raises:
        UnusableCryptoDataError: A market sell's bid rounds down to zero.
    """
    if side == "buy":
        return round_up(quote_value, terms.price_increment)
    price = round_down(quote_value, terms.price_increment)
    if not price:
        raise UnusableCryptoDataError(
            symbol=symbol,
            pair_id=terms.pair_id,
            field="CryptoQuote.bid_price",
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
            order, the ask as read for a market buy, and the price sent for a market sell.
            For a market order, that is the lower of the quote and the price sent.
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
) -> dict[str, JSONValue]:
    """Return the order's JSON body, with a fresh ``ref_id``.

    Its time in force is ``TIME_IN_FORCE``, the only one ``check_order`` accepts.
    """
    return {
        "account_id": account_id,
        "currency_pair_id": pair_id,
        "price": price,
        "quantity": quantity,
        "ref_id": str(uuid.uuid4()),
        "side": side,
        "time_in_force": TIME_IN_FORCE,
        "type": order_type,
    }


def post_order(state: ClientState, body: dict[str, JSONValue]) -> Routine[CryptoOrder | None]:
    """POST the order and read Robinhood's reply.

    Returns:
        The order as Robinhood answered it, or ``None`` when Robinhood accepted the order
        with a reply that has no body: the order is placed, so it must not be placed again.

    Raises:
        RequestFailedError: The POST failed. A failure that ``noting_outcome`` notes carries
            ``_request.entries``' ``PLACED_OUTCOME`` as its note.
        UnexpectedResponseError: The reply can't be read as an order, or has no order id;
            Robinhood may have placed it, and ``body`` holds the reply. It is a
            ``RequestFailedError``, so the order methods' advice for one applies: read the
            open orders and the recent order history before placing it again.
    """
    answer = yield from post_noting_outcome(state, ORDERS_URL, json=body, outcome=PLACED_OUTCOME)
    if answer.value is None:
        return None
    return order_of_reply(answer, url=ORDERS_URL, outcome=PLACED_OUTCOME)


def place_order(
    state: ClientState, spec: MarketOrderSpec | LimitOrderSpec
) -> Routine[CryptoOrder | None]:
    """Place one checked crypto order: read the account, pair and (market) quote, then POST.

    Args:
        state: The client's state.
        spec: The order as ``check_order`` returned it; its kind decides market or limit.

    Returns:
        Robinhood's reply as a ``CryptoOrder``, or ``None`` for a reply with no body.
    """
    account = yield from read_account(state)
    account_id = account_id_of(account, spec.symbol)
    pair = yield from read_pair_by_symbol(state, spec.symbol)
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
        reference = quote_value if spec.side == "buy" else price
    body = order_body(
        account_id=account_id,
        pair_id=terms.pair_id,
        price=written_price,
        quantity=_written_quantity(quantity_sent(spec, terms, reference), spec),
        side=spec.side,
        order_type=order_type,
    )
    return (yield from post_order(state, body))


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
