"""The crypto order placement routine and its parts, shared by every order method.

:func:`place_order` sends, in this order and each only if no refusal stopped it: the
crypto account read, the currency pairs read, the quote read for the pair (market orders
only) and one POST of the order. Every part is its own function: the checks in
``order_checks``, the price and quantity computation, the body and the POST. None logs,
retries or remembers. The request path resends the POST only after a 401, once the session
is renewed, with the same body and so the same ``ref_id``. No part swallows a request's
exception: a failure of the POST after it was sent, except a 4xx refusal, propagates with a note
that the order may have been placed. :func:`order_of_reply` turns a reply it can't read, or
one with no order id, into a request failure, because Robinhood may have acted on the POST.
"""

import uuid
from decimal import Decimal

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
    CheckedOrder,
    PairTerms,
    Side,
    account_id_of,
    check_on_increment,
    check_order,
    pair_terms,
    quote_price,
)
from greenrobin_stocks._crypto.order_errors import ROUNDS_TO_ZERO, UnusableCryptoDataError
from greenrobin_stocks._crypto.reads import read_account, read_pair_by_symbol, read_quote_by_id
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._models.numeric_input import plain_decimal
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError
from greenrobin_stocks._request.entries import Answer, post_noting_outcome

ORDERS_URL = "https://nummus.robinhood.com/orders/"
# What an unreadable reply to the order's POST says Robinhood may have done, the start of
# its error's detail.
PLACED_OUTCOME = "the order may have been placed"
# The note on a failure after the POST was sent, which also says what to read before trying
# again: each order call draws a new ref_id, so placing it again could place a second order.
PLACED_NOTE_OUTCOME = (
    f"{PLACED_OUTCOME}, so read the open orders and the recent order history before placing "
    "it again"
)


def check_caller_increments(checked: CheckedOrder, terms: PairTerms) -> None:
    """Refuse a caller's limit price or quantity off the pair's increment; never round it.

    A dollar amount isn't checked: only the quantity computed from it is sent.

    Raises:
        ValueError: The limit price isn't a multiple of the price increment, or a quantity
            isn't a multiple of the quantity step.
    """
    if checked.limit_price is not None:
        check_on_increment(
            checked.limit_price, terms.price_increment, name="limit_price", label="price increment"
        )
    if checked.amount_in == "quantity":
        check_on_increment(
            checked.amount, terms.quantity_step, name=checked.amount_name, label="quantity step"
        )


def order_price(checked: CheckedOrder, terms: PairTerms, quote_value: Decimal | None) -> Decimal:
    """Return the price sent: the limit price, or the market price from the quote.

    A market buy sends the ask rounded up to the price increment and a market sell the bid
    rounded down, so the price sent never makes the order stricter than the quote.

    Args:
        checked: The checked order.
        terms: The pair's checked terms.
        quote_value: The ask (buy) or bid (sell) as read; ``None`` for a limit order,
            which reads no quote.

    Raises:
        UnusableCryptoDataError: A market sell's bid rounds down to zero.
        ValueError: A market order given no quote price, a library defect.
    """
    if checked.limit_price is not None:
        return checked.limit_price
    if quote_value is None:
        raise ValueError("a market order's price needs its quote price")
    if checked.side == "buy":
        return round_up(quote_value, terms.price_increment)
    price = round_down(quote_value, terms.price_increment)
    if not price:
        raise UnusableCryptoDataError(
            symbol=checked.symbol,
            pair_id=terms.pair_id,
            field="CryptoQuote.bid_price",
            reason=ROUNDS_TO_ZERO,
        )
    return price


def order_quantity(
    checked: CheckedOrder, terms: PairTerms, price: Decimal, quote_value: Decimal | None
) -> Decimal:
    """Return the quantity sent: the caller's, or the by-dollar quantity.

    A by-dollar quantity is the amount at the reference price, rounded up to the quantity
    step: the limit price for a limit order, the ask as read for a market buy, and the
    price sent for a market sell. For a market order, that is the lower of the quote and
    the price sent.

    Args:
        checked: The checked order.
        terms: The pair's checked terms.
        price: The price sent.
        quote_value: The ask (buy) or bid (sell) as read; ``None`` for a limit order.

    Raises:
        ValueError: A market buy by dollar amount given no quote price, a library defect.
    """
    if checked.amount_in == "quantity":
        return checked.amount
    reference = price
    if checked.limit_price is None and checked.side == "buy":
        if quote_value is None:
            raise ValueError("a market buy's quantity needs its quote price")
        reference = quote_value
    return by_dollar_quantity(checked.amount, reference, terms.quantity_step)


def order_body(  # noqa: PLR0913 -- the body's keys, each passed by name
    *,
    account_id: str,
    pair_id: str,
    price: str,
    quantity: str,
    side: Side,
    order_type: str,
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
        with a reply that has no body: the order is placed, and its id is read from the open
        orders, or from the order history once it has filled, so it must not be placed again.

    Raises:
        RequestFailedError: The POST failed. A failure after it was sent, except a 4xx refusal,
            carries ``PLACED_NOTE_OUTCOME`` as a note.
        UnexpectedResponseError: The reply can't be read as an order, or has no order id.
            Robinhood may have placed it, and ``body`` holds the reply. It is a
            ``RequestFailedError``, as every ``UnexpectedResponseError`` is, so the order
            methods' advice for one applies: read the open orders and the recent order history
            before placing it again.
    """
    answer = yield from post_noting_outcome(
        state, ORDERS_URL, json=body, outcome=PLACED_NOTE_OUTCOME
    )
    if answer.value is None:
        return None
    return order_of_reply(answer, url=ORDERS_URL, outcome=PLACED_OUTCOME)


def order_of_reply(answer: Answer, *, url: str, outcome: str) -> CryptoOrder:
    """Read the reply to an order's or a cancel's POST as an order with an id.

    A JSON object with no id, such as ``{}`` or an error message sent with a success status,
    reads as an order whose fields are all ``None``; it isn't one, so it is refused too.

    Args:
        answer: The POST's answer, which has a body.
        url: The URL the POST was sent to.
        outcome: What Robinhood may have done, the error's detail up to its reason.

    Raises:
        UnexpectedResponseError: The reply isn't a JSON object, holds a value a field can't
            read, or has no order id; ``body`` holds the reply.
    """
    try:
        order = build(CryptoOrder, answer.value)
    except UnreadableFieldError as error:
        raise _unreadable_reply(answer, url, outcome, str(error)) from error
    if order.id is None:
        raise _unreadable_reply(answer, url, outcome, "it has no order id")
    return order


def _unreadable_reply(
    answer: Answer, url: str, outcome: str, reason: str
) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        method="POST",
        url=url,
        status=answer.status,
        body=answer.value,
        detail=f"{outcome}, but its reply can't be read: {reason}",
    )


def place_order(  # noqa: PLR0913 -- the order's arguments and its method's fixed choices
    state: ClientState,
    symbol: object,
    amount: object,
    side: object,
    *,
    amount_name: str,
    amount_in: object,
    limit_price: object,
    limit_required: bool,
    time_in_force: object,
) -> Routine[CryptoOrder | None]:
    """Place one crypto order: check, read the account, pair and (market) quote, then POST.

    Args:
        state: The client's state.
        symbol: The symbol, as the caller gave it.
        amount: The quantity or dollar amount, as given.
        side: The side, as given.
        amount_name: The amount's argument name in the method called.
        amount_in: ``"quantity"`` or ``"price"``, as given or fixed by the method.
        limit_price: The limit price, as given; ``None`` for a market order.
        limit_required: Whether the method requires a limit price.
        time_in_force: The time in force, as given.

    Returns:
        Robinhood's reply as a ``CryptoOrder``, or ``None`` for a reply with no body.
    """
    checked = check_order(
        symbol,
        amount,
        side,
        amount_name=amount_name,
        amount_in=amount_in,
        limit_price=limit_price,
        limit_required=limit_required,
        time_in_force=time_in_force,
    )
    account = yield from read_account(state)
    account_id = account_id_of(account, checked.symbol)
    pair = yield from read_pair_by_symbol(state, checked.symbol)
    terms = pair_terms(pair, checked.symbol)
    check_caller_increments(checked, terms)
    quote_value = None
    if checked.limit_price is None:
        quote = yield from read_quote_by_id(state, terms.pair_id)
        quote_value = quote_price(
            quote, side=checked.side, symbol=checked.symbol, pair_id=terms.pair_id
        )
    price = order_price(checked, terms, quote_value)
    quantity = order_quantity(checked, terms, price, quote_value)
    body = order_body(
        account_id=account_id,
        pair_id=terms.pair_id,
        price=_written_price(price, checked),
        quantity=_written_quantity(quantity, checked),
        side=checked.side,
        order_type="market" if checked.limit_price is None else "limit",
    )
    return (yield from post_order(state, body))


def _written_price(price: Decimal, checked: CheckedOrder) -> str:
    # A caller's price or quantity keeps its digits, trailing zeros included; a computed one,
    # which carries the increments' places, goes in its shortest form, the same number.
    if checked.limit_price is not None:
        return plain_decimal(price)
    return plain_decimal(shortest(price))


def _written_quantity(quantity: Decimal, checked: CheckedOrder) -> str:
    if checked.amount_in != "price":
        return plain_decimal(quantity)
    try:
        return plain_decimal(shortest(quantity))
    except ValueError as error:
        # A by-dollar quantity is a whole number of steps, so it has no more decimal places
        # than the step, which pair_terms found writable: only its whole part can be too long.
        msg = (
            f"{checked.amount_name} is too large for this price: the quantity it buys is too "
            "long to send"
        )
        raise ValueError(msg) from error
