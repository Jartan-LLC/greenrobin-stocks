"""Spread placement: the legs' options, the checks they allow, the account, then one POST.

A spread sends, in this order, each leg's lookup requests in leg order, for an index
spread with a leg by id one ``indexes/`` read, the account read and one POST, and nothing
else. A net price below 3.00 off the legs' coarsest tick stops it after the legs' lookups,
before the ``indexes/`` read. The find step with its opening rule, the tick step, and the
account, body and send step, are placement's: the single leg calls the same find and send
definitions. No exception is caught here:
any raised after the POST, an unreadable reply included, may follow an order Robinhood
accepted, and the spread methods' docstrings say what a caller does then.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._option_orders._history import OptionOrder
from greenrobin_stocks._option_orders._placement import OrderLeg, check_spread_tick, place_order
from greenrobin_stocks._option_orders._spreads.legs import SpreadSpec
from greenrobin_stocks._option_orders._spreads.resolution import (
    check_distinct_options,
    found_option_urls,
    resolve_spread_legs,
)
from greenrobin_stocks._option_orders._spreads.underlying import check_leg_underlyings


def place_spread(state: ClientState, spec: SpreadSpec) -> Routine[OptionOrder]:
    """Place one checked spread: the legs' lookups, their checks, the account, one POST.

    Args:
        state: The client's state.
        spec: The checked spread.

    Returns:
        The order Robinhood sends back, with ``.raw``.

    Raises:
        ValueError: An opening leg's option isn't tradable, two legs found the same option, the
            net price is below 3.00 and off the legs' coarsest tick, or a leg by id is of
            another symbol (on an index spread, not on a chain the index lists); no account read
            and no POST follow.
        IncompleteResponseError: A found option has no ``id`` or ``url``, or an opening leg's
            option has no ``state`` or ``tradability``.
        DefaultAccountError: Without an account number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        UnreadableFieldError: A read before the POST can't be read; no order is sent.
        RequestFailedError: A request failed, or the reply to the POST holds no order with an
            id (``UnexpectedResponseError``).
    """
    options = yield from resolve_spread_legs(state, spec.legs)
    check_distinct_options(spec.legs, options)
    check_spread_tick(spec.price, [found.option.min_ticks for found in options])
    yield from check_leg_underlyings(state, spec.symbol, spec.legs, options)
    urls = found_option_urls(options)
    return (
        yield from place_order(
            state,
            spec.account_number,
            direction=spec.direction,
            time_in_force=spec.time_in_force,
            legs=[
                OrderLeg(leg.position_effect, leg.side, leg.ratio_quantity, url)
                for leg, url in zip(spec.legs, urls, strict=True)
            ],
            order_type="limit",
            trigger="immediate",
            quantity=spec.quantity,
            price=spec.price,
        )
    )
