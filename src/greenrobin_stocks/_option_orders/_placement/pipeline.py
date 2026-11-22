"""The effectful stages of an option order: the option lookup, the send step, and placement.

A single-leg placement sends, in this order, the lookup's reads, the account read and one
POST, and nothing else. A price off the found option's tick stops it after the lookup, with
no account read and no POST. Any exception raised after the POST may follow an order
Robinhood accepted, so a caller reads the open orders before trying again. The send step is
the only one that catches: it raises a reply it can't read as an order again as
``UnexpectedResponseError``, a ``RequestFailedError``, so that rule covers it.
"""

from greenrobin_stocks._accounts import resolve_account
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import IncompleteResponseError
from greenrobin_stocks._models.errors import UnreadableFieldError
from greenrobin_stocks._option_orders._history import (
    OPTION_ORDERS_URL,
    OptionOrder,
    build_option_order,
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
    option_for_id,
)
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError
from greenrobin_stocks._request.entries import exchange


def find_option(state: ClientState, target: ContractTarget | IdTarget) -> Routine[OptionInstrument]:
    """Find the option an order names, with one option lookup.

    Args:
        state: The client's state.
        target: The option, by contract or by id.

    Returns:
        The option the lookup returns, with its ``id`` and ``url``.

    Raises:
        OptionNotFoundError: The lookup raises it; every lookup error passes unchanged.
    """
    if isinstance(target, IdTarget):
        return (yield from option_for_id(state, target.option_id))
    return (
        yield from option_for_contract(
            state, target.symbol, target.expiration_date, target.strike, target.option_type
        )
    )


def send_option_order(
    state: ClientState, body: dict[str, JSONValue], *, account_number: str | None
) -> Routine[OptionOrder]:
    """POST one option order once and read Robinhood's reply.

    Args:
        state: The client's state.
        body: The order's body.
        account_number: The caller's checked account number, sent as ``account_numbers``
            in the query; ``None`` sends no query.

    Returns:
        The order Robinhood sends back, with ``.raw``.

    Raises:
        UnexpectedResponseError: The reply is empty or can't be read as an order. Robinhood
            may have placed it, so this is a ``RequestFailedError``, the failure the order
            methods tell a caller to read the open orders after, and ``body`` holds the reply.
        RequestFailedError: The POST failed; it is not sent again.
    """
    params = None if account_number is None else {"account_numbers": account_number}
    answer = yield from exchange(
        state, "POST", OPTION_ORDERS_URL, params=params, json=body, data=None, hooked=True
    )
    try:
        return build_option_order(answer.value)
    except UnreadableFieldError as error:
        raise UnexpectedResponseError(
            method="POST",
            url=OPTION_ORDERS_URL,
            status=answer.status,
            body=answer.value,
            detail=f"the order may have been placed, but its reply can't be read: {error}",
        ) from error


def place_single_leg(state: ClientState, spec: SingleLegSpec) -> Routine[OptionOrder]:
    """Place one checked single-leg order: lookup, ticks, account, then one POST.

    Args:
        state: The client's state.
        spec: The checked order.

    Returns:
        The order Robinhood sends back, with ``.raw``.

    Raises:
        ValueError: A price is off the found option's tick; nothing more is sent.
        IncompleteResponseError: The option or the account has no ``url``.
        DefaultAccountError: Without an account number, no single default is marked.
        UnreadableFieldError: A read before the POST can't be read; no order is sent.
        RequestFailedError: A request failed, or the reply to the POST is empty or can't be
            read as an order (``UnexpectedResponseError``).
    """
    option = yield from find_option(state, spec.target)
    if option.url is None:
        raise IncompleteResponseError("url")
    for price in (spec.limit_price, spec.stop_price):
        if price is not None:
            check_tick(price.value, price.name, option.min_ticks)
    account = yield from resolve_account(state, spec.account_number)
    if account.url is None:
        raise IncompleteResponseError("url")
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
    return (yield from send_option_order(state, body, account_number=spec.account_number))
