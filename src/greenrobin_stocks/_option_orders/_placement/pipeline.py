"""The effectful stages of an option order: the option lookup, the send step, and placement.

A single-leg placement sends, in this order, the lookup's reads, the account read and one POST, and
nothing else. A price off the found option's tick stops it after the lookup, with no account read
and no POST. Any exception raised after the POST may follow an order Robinhood accepted; the order
methods' docstrings and ``_PLACED_OUTCOME`` say what a caller does then. The send step posts with
``post_noting_outcome``, so a failure of the POST after it was sent, except a 4xx refusal other than
a 408 or 409, carries ``_PLACED_OUTCOME`` as a note. It reads the reply with history's
``order_of_reply``, which raises a reply that holds no order with an id as
``UnexpectedResponseError``, a ``RequestFailedError``, so that advice applies to it too.
"""

from typing import cast

from greenrobin_stocks._accounts import resolve_account
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._option_orders._history import (
    OPTION_ORDERS_URL,
    OptionOrder,
    order_of_reply,
)
from greenrobin_stocks._option_orders._placement.bodies import OrderLeg, build_order_body
from greenrobin_stocks._option_orders._placement.checks import (
    ContractTarget,
    IdTarget,
    SingleLegSpec,
)
from greenrobin_stocks._option_orders._placement.ticks import check_tick
from greenrobin_stocks._options import (
    OptionInstrument,
    option_for_contract,
    option_for_order_by_id,
)
from greenrobin_stocks._request import IncompleteResponseError, JSONValue
from greenrobin_stocks._request.entries import post_noting_outcome

# A copy of the stock pipeline's _PLACED_OUTCOME, whose comment gives the reason; a change
# to the text belongs in both.
_PLACED_OUTCOME = (
    "the order may have been placed, so read the open orders and the recent order history "
    "before placing it again"
)


def find_option(
    state: ClientState, target: ContractTarget | IdTarget, *, opening: bool
) -> Routine[OptionInstrument]:
    """Find the option an order names, with one option lookup.

    Args:
        state: The client's state.
        target: The option, by contract or by id.
        opening: Whether the order opens a position; only the lookup by id uses it, since
            the lookup by contract finds only active options.

    Returns:
        The option the lookup returns, with its ``id`` and ``url``.

    Raises:
        OptionNotFoundError: The lookup raises it; every lookup error passes unchanged.
        InactiveOptionError: ``opening`` is true and the option, named by id, isn't active.
    """
    if isinstance(target, IdTarget):
        # option_for_order_by_id checks the id, whatever its type, before its request.
        return (
            yield from option_for_order_by_id(state, cast("str", target.option_id), opening=opening)
        )
    return (
        yield from option_for_contract(
            state, target.symbol, target.expiration_date, target.strike, target.option_type
        )
    )


def send_option_order(
    state: ClientState, body: dict[str, JSONValue], *, account_number: str | None
) -> Routine[OptionOrder]:
    """POST one option order, resent only after a 401, and read Robinhood's reply.

    Args:
        state: The client's state.
        body: The order's body.
        account_number: The number of the listing entry the caller's account number
            matched, in the listing's spelling, sent as ``account_numbers`` in the query;
            ``None`` sends no query.

    Returns:
        The order Robinhood sends back, with ``.raw``.

    Raises:
        UnexpectedResponseError: The success reply has no body, isn't a JSON object, holds a
            value a field can't read, or has no order id. Robinhood may have placed the
            order, and ``body`` holds the reply. It is a ``RequestFailedError``, as every
            ``UnexpectedResponseError`` is.
        RequestFailedError: The POST failed; only a 401 resends it. A failure after the POST was
            sent, except a 4xx refusal other than a 408 or 409, carries ``_PLACED_OUTCOME`` as a
            note.
    """
    params = None if account_number is None else {"account_numbers": account_number}
    answer = yield from post_noting_outcome(
        state, OPTION_ORDERS_URL, params=params, json=body, outcome=_PLACED_OUTCOME
    )
    return order_of_reply(answer, url=OPTION_ORDERS_URL, outcome=_PLACED_OUTCOME)


def place_single_leg(state: ClientState, spec: SingleLegSpec) -> Routine[OptionOrder]:
    """Place one checked single-leg order: lookup, ticks, account, then one POST.

    Args:
        state: The client's state.
        spec: The checked order.

    Returns:
        The order Robinhood sends back, with ``.raw``.

    Raises:
        ValueError: A price is off the found option's tick; nothing more is sent.
        IncompleteResponseError: The option has no ``url``.
        DefaultAccountError: Without an account number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        UnreadableFieldError: A read before the POST can't be read; no order is sent.
        RequestFailedError: A request failed, or the reply to the POST holds no order with an
            id (``UnexpectedResponseError``).
    """
    option = yield from find_option(state, spec.target, opening=spec.position_effect != "close")
    if option.url is None:
        raise IncompleteResponseError("url")
    for price in (spec.limit_price, spec.stop_price):
        if price is not None:
            check_tick(price.value, price.name, option.min_ticks)
    account = yield from resolve_account(state, spec.account_number)
    body = build_order_body(
        account_url=account.url,
        direction=spec.direction,
        time_in_force=spec.time_in_force,
        legs=[OrderLeg(spec.position_effect, spec.side, 1, option.url)],
        order_type="market" if spec.kind == "market" else "limit",
        trigger="stop" if spec.kind == "stop_limit" else "immediate",
        quantity=spec.quantity,
        price=None if spec.limit_price is None else spec.limit_price.value,
        stop_price=None if spec.stop_price is None else spec.stop_price.value,
    )
    number = None if spec.account_number is None else account.number
    return (yield from send_option_order(state, body, account_number=number))
