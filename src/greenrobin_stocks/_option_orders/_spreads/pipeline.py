"""Spread placement: the legs' options, the checks they allow, the account, then one POST.

A spread sends, in this order, each leg's lookup requests in leg order, for an index
spread with a leg by id one ``indexes/`` read, the account read and one POST, and nothing
else. The account, the body and the send step are placement's. No exception is caught here:
any raised after the POST, an unreadable reply included, may follow an order Robinhood
accepted, and the spread methods' docstrings say what a caller does then.
"""

from greenrobin_stocks._accounts import resolve_account
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._option_orders._history import OptionOrder
from greenrobin_stocks._option_orders._placement import (
    IdTarget,
    OrderLeg,
    build_order_body,
    send_option_order,
)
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
        ValueError: Two legs found the same option, or a leg by id is of another symbol (on
            an index spread, not on a chain the index lists); no account read and no POST
            follow.
        IncompleteResponseError: A found option has no ``id`` or ``url``.
        DefaultAccountError: Without an account number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        UnreadableFieldError: A read before the POST can't be read; no order is sent.
        RequestFailedError: A request failed, or the reply to the POST holds no order with an
            id (``UnexpectedResponseError``).
    """
    options = yield from resolve_spread_legs(state, spec.legs)
    check_distinct_options(spec.legs, options)
    urls = found_option_urls(options)
    id_legs = [
        (leg.index, found.option)
        for leg, found in zip(spec.legs, options, strict=True)
        if isinstance(leg.target, IdTarget)
    ]
    yield from check_leg_underlyings(state, spec.symbol, id_legs)
    account = yield from resolve_account(state, spec.account_number)
    body = build_order_body(
        account_url=account.url,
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
    number = None if spec.account_number is None else account.number
    return (yield from send_option_order(state, body, account_number=number))
