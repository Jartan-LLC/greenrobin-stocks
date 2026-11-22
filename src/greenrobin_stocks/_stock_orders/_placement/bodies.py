"""Stage 5 of stock placement: one request body per order kind, from a checked order and the reads.

Nothing here sends a request. ``build_body`` is not pure: it draws a random ``ref_id`` and
writes ``bid_ask_timestamp`` in the host's local zone. A caller number is sent as the
numeric-input rule writes the checked value, never rounded. A number the library computes is
put on its increment by ``increments``: the market-buy collar is the ask rounded up; a
trailing sell's stop is rounded up and a trailing buy's down, toward the market, and a
trailing buy's limit is :func:`trailing_buy_limit` of its stop; the informational ``ask_price``
and ``bid_price`` are rounded to the nearest, half up, on their band alone; a by-dollar
quantity is rounded up to ``increments.QUANTITY_PLACES`` places.

Fields, per kind (``—`` absent; every kind also sends the account, instrument, symbol,
quantity, ``ref_id``, ``time_in_force``, ``side``, ``market_hours`` and ``extended_hours``):

========================  =========  ===========  ==============  ===========
Kind                      ``type``   ``trigger``  ``price``       ``stop_price``
========================  =========  ===========  ==============  ===========
market buy                limit      immediate    collar          —
market sell               market     immediate    —               —
limit                     limit      immediate    caller limit    ``null``
stop-loss buy             market     stop         caller stop     caller stop
stop-loss sell            market     stop         —               caller stop
stop-limit                limit      stop         caller limit    caller stop
trailing sell             market     stop         —               computed
trailing buy              market     stop         computed        computed
========================  =========  ===========  ==============  ===========

A market buy also sends ``preset_percent_limit`` :data:`MARKET_BUY_COLLAR`. Every kind but
the trailing stops sends ``ask_price``, ``bid_price``, ``bid_ask_timestamp`` and
``order_form_version`` :data:`ORDER_FORM_VERSION`; the trailing stops send ``trailing_peg``
instead. A tax-lot sell has its market or limit sell body built here with its own
``order_form_version``, then adds its lot and fee fields.

A quote side the order isn't sized, collared or computed from is sent as Robinhood quoted it,
rounded on its band, whatever its sign: refusing a zero or negative one would block an order
that never uses it, such as a buy on a thinly traded symbol whose bid is zero.
"""

import datetime
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from greenrobin_stocks._market_data import StockQuote, select_price
from greenrobin_stocks._models.numeric_input import plain_decimal
from greenrobin_stocks._request import IncompleteResponseError, JSONValue
from greenrobin_stocks._stock_orders._placement.checks import OrderSpec
from greenrobin_stocks._stock_orders._placement.increments import (
    dollar_quantity,
    shape_price,
    trailing_buy_limit,
    trailing_stop,
)

ORDER_FORM_VERSION: Final = 4
MARKET_BUY_COLLAR: Final = "0.05"
TIMESTAMP_FORMAT: Final = "%Y-%m-%d %H:%M:%S.%f"


@dataclass(frozen=True, slots=True)
class Reads:
    """What placement read before building a body.

    Attributes:
        account_url: The resolved account's ``url``.
        instrument_url: The instrument's ``url``.
        tick: The instrument's ``min_tick_size``, or ``None``.
        quote: The symbol's quote.
        now: The client clock's time, in seconds since the epoch.
    """

    account_url: str
    instrument_url: str
    tick: Decimal | None
    quote: StockQuote
    now: float


def new_ref_id() -> str:
    """Give a new order's ``ref_id``, unique to the order.

    Returns:
        A random UUID, as text.
    """
    return str(uuid.uuid4())


def bid_ask_timestamp(now: float) -> str:
    """Write the ``bid_ask_timestamp`` field for a time.

    Args:
        now: Seconds since the epoch.

    Returns:
        The host's local wall time at ``now``, as ``YYYY-MM-DD HH:MM:SS.ffffff``.
    """
    moment = datetime.datetime.fromtimestamp(now, datetime.UTC).astimezone()
    return moment.strftime(TIMESTAMP_FORMAT)


def build_body(
    spec: OrderSpec, reads: Reads, *, order_form_version: int = ORDER_FORM_VERSION
) -> dict[str, JSONValue]:
    """Build the request body of one order.

    Args:
        spec: The checked order.
        reads: The account, instrument, quote and time read for it.
        order_form_version: The ``order_form_version`` every kind but the trailing stops
            sends.

    Returns:
        A new body for each call, which the caller may extend.

    Raises:
        IncompleteResponseError: The quote lacks a price the order needs, or the quote price
            a by-dollar order is sized at, a market buy's collar is set from, or a trailing
            stop is computed from is zero or negative. A zero or negative side the order
            isn't computed from raises nothing and is sent as quoted.
        ValueError: A trailing sell's stop price would be at or below zero; a trailing stop's
            rounded stop price isn't below the last trade price for a sell or above it for a
            buy; or ``spec`` lacks a price its kind sends.
    """
    body: dict[str, JSONValue] = {
        "account": reads.account_url,
        "instrument": reads.instrument_url,
        "symbol": spec.symbol,
    }
    if spec.kind == "trailing_stop":
        body.update(_trailing_fields(spec, reads))
    else:
        body.update(_quoted_fields(spec, reads, order_form_version))
    body.update(
        {
            "ref_id": new_ref_id(),
            "time_in_force": spec.time_in_force,
            "side": spec.side,
            "market_hours": spec.market_hours,
            "extended_hours": spec.market_hours != "regular_hours",
        }
    )
    return body


def _quoted_fields(spec: OrderSpec, reads: Reads, order_form_version: int) -> dict[str, JSONValue]:
    ask = select_price(reads.quote, price_type="ask_price")
    bid = select_price(reads.quote, price_type="bid_price")
    sized_price, sized_field = (ask, "ask_price") if spec.side == "buy" else (bid, "bid_price")
    # A side the order isn't computed from skips _usable, as the module docstring says; a
    # negative one is outside shape_price's zero-or-greater input and gets the below-$1 band's
    # places.
    fields: dict[str, JSONValue] = {
        "ask_price": plain_decimal(shape_price(ask, "half_up")),
        "bid_price": plain_decimal(shape_price(bid, "half_up")),
        "bid_ask_timestamp": bid_ask_timestamp(reads.now),
        "quantity": _quantity(spec, price=sized_price, field=sized_field),
        "order_form_version": order_form_version,
    }
    fields.update(_kind_fields(spec, ask, reads.tick))
    return fields


def _quantity(spec: OrderSpec, *, price: Decimal, field: str) -> str:
    if spec.quantity is not None:
        return plain_decimal(spec.quantity)
    if spec.amount_in_dollars is None:
        msg = "an order spec holds neither a quantity nor an amount"
        raise ValueError(msg)
    return plain_decimal(
        dollar_quantity(spec.amount_in_dollars, _usable(spec, price=price, field=field))
    )


def _usable(spec: OrderSpec, *, price: Decimal, field: str) -> Decimal:
    """Return the quote price an order is computed from, refusing one not above zero.

    A zero or negative price is Robinhood's data, not the caller's argument, so it raises the
    error an absent price raises rather than ``ValueError``.
    """
    if not price > 0:
        raise IncompleteResponseError(field, subject=spec.symbol)
    return price


def _kind_fields(spec: OrderSpec, ask: Decimal, tick: Decimal | None) -> dict[str, JSONValue]:
    if spec.kind == "market":
        if spec.side == "sell":
            return {"type": "market", "trigger": "immediate"}
        collar = plain_decimal(
            shape_price(_usable(spec, price=ask, field="ask_price"), "up", tick=tick)
        )
        return {
            "type": "limit",
            "trigger": "immediate",
            "price": collar,
            "preset_percent_limit": MARKET_BUY_COLLAR,
        }
    if spec.kind == "limit":
        limit = _caller_price(spec, spec.limit_price, "limit_price")
        return {"type": "limit", "trigger": "immediate", "price": limit, "stop_price": None}
    if spec.kind == "stop_loss":
        stop = _caller_price(spec, spec.stop_price, "stop_price")
        fields: dict[str, JSONValue] = {"type": "market", "trigger": "stop", "stop_price": stop}
        if spec.side == "buy":
            fields["price"] = stop
        return fields
    if spec.kind == "stop_limit":
        limit = _caller_price(spec, spec.limit_price, "limit_price")
        stop = _caller_price(spec, spec.stop_price, "stop_price")
        return {"type": "limit", "trigger": "stop", "price": limit, "stop_price": stop}
    msg = f"no quoted order body is built for a {spec.kind!r} order"
    raise ValueError(msg)


def _caller_price(spec: OrderSpec, price: Decimal | None, name: str) -> str:
    # A spec built by hand can skip the builders; a null price would go out on a real order.
    if price is None:
        msg = f"a {spec.kind!r} order spec lacks its {name}"
        raise ValueError(msg)
    return plain_decimal(price)


def _trailing_fields(spec: OrderSpec, reads: Reads) -> dict[str, JSONValue]:
    if spec.quantity is None or spec.trail_amount is None or spec.trail_type is None:
        msg = "a trailing-stop spec lacks its quantity, trail or trail type"
        raise ValueError(msg)
    last = _usable(
        spec,
        price=select_price(reads.quote, include_extended_hours=False),
        field="last_trade_price",
    )
    sell = spec.side == "sell"
    exact = trailing_stop(
        last, spec.trail_amount, percentage=spec.trail_type == "percentage", sell=sell
    )
    trail = plain_decimal(spec.trail_amount)
    if not exact > 0:
        msg = f"trail_amount is {trail}, but the stop price would be at or below zero"
        raise ValueError(msg)
    stop = shape_price(exact, "up" if sell else "down", tick=reads.tick)
    # A trail under one increment rounds onto or past the last price.
    triggers_at_once = stop >= last if sell else stop <= last
    if triggers_at_once:
        direction = "below" if sell else "above"
        msg = (
            f"trail_amount is {trail}, but the stop price rounded to its increment, "
            f"{plain_decimal(stop)}, would not be {direction} the last trade price, "
            f"{plain_decimal(last)}"
        )
        raise ValueError(msg)
    fields: dict[str, JSONValue] = {
        "quantity": plain_decimal(spec.quantity),
        "type": "market",
        "trigger": "stop",
        "stop_price": plain_decimal(stop),
        "trailing_peg": (
            {"type": "percentage", "percentage": trail}
            if spec.trail_type == "percentage"
            else {"type": "price", "price": {"amount": trail, "currency_code": "USD"}}
        ),
    }
    if not sell:
        fields["price"] = plain_decimal(trailing_buy_limit(stop, tick=reads.tick))
    return fields
