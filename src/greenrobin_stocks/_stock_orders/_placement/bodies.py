"""Stage 5 of stock placement: one request body per order kind, from a checked order and the reads.

Nothing here sends a request. ``build_body`` draws no random value: it takes the order's
``ref_id`` from its caller. It is not pure only in that it writes ``bid_ask_timestamp`` in the
host's local zone. A caller number is sent as the numeric-input rule writes the checked value,
never rounded. A number the library computes is put on its increment by ``increments``: the
market-buy collar is the ask rounded up; a trailing sell's stop is rounded up and a trailing
buy's down, toward the market, and a trailing buy's limit is :func:`trailing_buy_limit` of its
stop; the informational ``ask_price`` and ``bid_price`` are rounded to the nearest, half up, on
their band alone.

Fields, per kind (``—`` absent; every kind also sends the account, instrument, symbol,
``ref_id``, ``time_in_force``, ``side`` and ``market_hours``, and every kind but the by-dollar
orders sends ``quantity`` and ``extended_hours``):

========================  =========  ===========  ==============  ===========
Kind                      ``type``   ``trigger``  ``price``       ``stop_price``
========================  =========  ===========  ==============  ===========
market buy                limit      immediate    collar          —
by-dollar                 market     immediate    —               —
market sell               market     immediate    —               —
limit                     limit      immediate    caller limit    ``null``
stop-loss buy             market     stop         caller stop     caller stop
stop-loss sell            market     stop         —               caller stop
stop-limit                limit      stop         caller limit    caller stop
trailing sell             market     stop         —               computed
trailing buy              market     stop         computed        computed
========================  =========  ===========  ==============  ===========

A market buy also sends ``preset_percent_limit`` :data:`MARKET_BUY_COLLAR`. A by-dollar order is
Robinhood's dollar-based order: it sends ``dollar_based_amount`` (the amount, in ``USD``) and
``position_effect`` (``"open"`` for a buy, ``"close"`` for a sell) in place of a quantity, and
Robinhood sizes the order from the amount.
Every kind but the trailing stops sends ``ask_price``, ``bid_price`` and ``bid_ask_timestamp``,
and ``order_form_version`` :data:`ORDER_FORM_VERSION`, or :data:`DOLLAR_ORDER_FORM_VERSION` for
a by-dollar order; the trailing stops send ``trailing_peg`` instead. A tax-lot sell has its market
or limit sell body built here with its own ``order_form_version``, then adds its lot and fee
fields.

Only the quote side an order is collared from must be present and above zero: the ask for a
market buy. A side the order isn't collared or computed from is sent as Robinhood quoted it:
rounded on its band, whatever its sign, or ``null`` when the quote has none. Refusing it would
block an order that never uses it, such as a buy on a thinly traded symbol whose bid is zero or
absent. A by-dollar order uses neither side.
"""

import datetime
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal, assert_never

from greenrobin_stocks._inputs.numeric_input import plain_decimal
from greenrobin_stocks._market_data import StockQuote, select_price
from greenrobin_stocks._request import IncompleteResponseError, JSONValue
from greenrobin_stocks._stock_orders._placement.checks import (
    DollarSpec,
    LimitSpec,
    MarketSpec,
    OrderSpec,
    StopLimitSpec,
    StopLossSpec,
    TrailingSpec,
)
from greenrobin_stocks._stock_orders._placement.increments import (
    shape_price,
    trailing_buy_limit,
    trailing_stop,
)

ORDER_FORM_VERSION: Final = 4
DOLLAR_ORDER_FORM_VERSION: Final = 7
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
    spec: OrderSpec,
    reads: Reads,
    *,
    ref_id: str,
    order_form_version: int = ORDER_FORM_VERSION,
) -> dict[str, JSONValue]:
    """Build the request body of one order.

    Args:
        spec: The checked order.
        reads: The account, instrument, quote and time read for it.
        ref_id: The order's ``ref_id``, sent as given.
        order_form_version: The ``order_form_version`` every kind but the trailing stops and
            the by-dollar orders sends.

    Returns:
        A new body for each call, which the caller may extend.

    Raises:
        IncompleteResponseError: The quote price a market buy's collar is set from, or a
            trailing stop is computed from, is absent, zero or negative. A side the order isn't
            computed from raises nothing and is sent as quoted, ``null`` when absent.
        ValueError: A trailing sell's stop price would be at or below zero; a trailing stop's
            rounded stop price isn't below the last trade price for a sell or above it for a
            buy.
    """
    body: dict[str, JSONValue] = {
        "account": reads.account_url,
        "instrument": reads.instrument_url,
        "symbol": spec.symbol,
    }
    flagged = True
    if isinstance(spec, TrailingSpec):
        body.update(_trailing_fields(spec, reads))
    elif isinstance(spec, DollarSpec):
        body.update(_dollar_fields(spec, reads))
        # Robinhood's dollar-based body, as accepted live, carries no extended_hours flag.
        flagged = False
    else:
        body.update(_quoted_fields(spec, reads, order_form_version))
    body.update(
        {
            "ref_id": ref_id,
            "time_in_force": spec.time_in_force,
            "side": spec.side,
            "market_hours": spec.market_hours,
        }
    )
    if flagged:
        body["extended_hours"] = spec.market_hours != "regular_hours"
    return body


QuotedSpec = MarketSpec | LimitSpec | StopLossSpec | StopLimitSpec


def _dollar_fields(spec: DollarSpec, reads: Reads) -> dict[str, JSONValue]:
    return {
        "ask_price": _as_quoted(reads.quote.ask_price),
        "bid_price": _as_quoted(reads.quote.bid_price),
        "bid_ask_timestamp": bid_ask_timestamp(reads.now),
        "dollar_based_amount": {
            "amount": plain_decimal(spec.amount_in_dollars),
            "currency_code": "USD",
        },
        "order_form_version": DOLLAR_ORDER_FORM_VERSION,
        "position_effect": "open" if spec.side == "buy" else "close",
        "type": "market",
        "trigger": "immediate",
    }


def _quoted_fields(spec: QuotedSpec, reads: Reads, order_form_version: int) -> dict[str, JSONValue]:
    fields: dict[str, JSONValue] = {
        "ask_price": _as_quoted(reads.quote.ask_price),
        "bid_price": _as_quoted(reads.quote.bid_price),
        "bid_ask_timestamp": bid_ask_timestamp(reads.now),
        "quantity": plain_decimal(spec.quantity),
        "order_form_version": order_form_version,
    }
    fields.update(_kind_fields(spec, reads.quote, reads.tick))
    return fields


def _as_quoted(side: Decimal | None) -> str | None:
    # A side sent as quoted skips _usable, as the module docstring says; a negative one is
    # rounded on the below-$1 band, to the nearest like any other.
    return None if side is None else plain_decimal(shape_price(side, "half_up"))


def _needed(
    spec: QuotedSpec, quote: StockQuote, field: Literal["ask_price", "bid_price"]
) -> Decimal:
    """Return the side an order is collared from, refusing one absent or not above zero."""
    return _usable(spec, price=select_price(quote, price_type=field), field=field)


def _usable(spec: OrderSpec, *, price: Decimal, field: str) -> Decimal:
    """Return the quote price an order is computed from, refusing one not above zero.

    A zero or negative price is Robinhood's data, not the caller's argument, so it raises the
    error an absent price raises rather than ``ValueError``.
    """
    if not price > 0:
        raise IncompleteResponseError(field, subject=spec.symbol)
    return price


def _kind_fields(spec: QuotedSpec, quote: StockQuote, tick: Decimal | None) -> dict[str, JSONValue]:
    match spec:
        case MarketSpec():
            if spec.side == "sell":
                return {"type": "market", "trigger": "immediate"}
            collar = plain_decimal(shape_price(_needed(spec, quote, "ask_price"), "up", tick=tick))
            return {
                "type": "limit",
                "trigger": "immediate",
                "price": collar,
                "preset_percent_limit": MARKET_BUY_COLLAR,
            }
        case LimitSpec():
            limit = plain_decimal(spec.limit_price)
            return {"type": "limit", "trigger": "immediate", "price": limit, "stop_price": None}
        case StopLossSpec():
            stop = plain_decimal(spec.stop_price)
            fields: dict[str, JSONValue] = {"type": "market", "trigger": "stop", "stop_price": stop}
            if spec.side == "buy":
                fields["price"] = stop
            return fields
        case StopLimitSpec():
            limit = plain_decimal(spec.limit_price)
            stop = plain_decimal(spec.stop_price)
            return {"type": "limit", "trigger": "stop", "price": limit, "stop_price": stop}
        case _:
            assert_never(spec)


def _trailing_fields(spec: TrailingSpec, reads: Reads) -> dict[str, JSONValue]:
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
