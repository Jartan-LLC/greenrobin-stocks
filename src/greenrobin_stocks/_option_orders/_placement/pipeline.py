"""The effectful stages of an option order: the option lookup, the send step, and placement.

A single-leg placement sends, in this order, the lookup's reads, the account read and one
POST, and nothing else. A price off the found option's tick stops it after the lookup, with
no account read and no POST. No exception is caught: any raised after the POST may follow an
order Robinhood accepted, so a caller reads the open orders before trying again.
"""

from greenrobin_stocks._accounts import resolve_account
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import IncompleteResponseError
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
from greenrobin_stocks._request import JSONValue, request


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
    """POST one option order and read Robinhood's answer.

    Args:
        state: The client's state.
        body: The order's body.
        account_number: The caller's checked account number, sent as ``account_numbers``
            in the query; ``None`` sends no query.

    Returns:
        The order Robinhood sends back, with ``.raw``.

    Raises:
        UnreadableFieldError: The answer is empty or isn't an order object.
        RequestFailedError: The POST failed; it is not sent again.
    """
    params = None if account_number is None else {"account_numbers": account_number}
    answer = yield from request(state, "POST", OPTION_ORDERS_URL, params=params, json=body)
    return build_option_order(answer)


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
        UnreadableFieldError: The answer is empty or isn't an order object.
        RequestFailedError: A request failed.
    """
    option = yield from find_option(state, spec.target)
    if option.url is None:
        raise IncompleteResponseError("url")
    for name, price in spec.prices:
        check_tick(price, name, option.min_ticks)
    account = yield from resolve_account(state, spec.account_number)
    if account.url is None:
        raise IncompleteResponseError("url")
    # Stage 1 matched the prices to the kind: the limit price first, then the stop price.
    price = spec.prices[0][1] if spec.prices else None
    stop_price = spec.prices[1][1] if spec.kind == "stop_limit" else None
    body = build_order_body(
        account_url=account.url,
        direction=spec.direction,
        time_in_force=spec.time_in_force,
        legs=[OrderLeg(spec.position_effect, spec.side, 1, option.url)],
        order_type="market" if spec.kind == "market" else "limit",
        trigger="stop" if spec.kind == "stop_limit" else "immediate",
        quantity=spec.quantity,
        price=price,
        stop_price=stop_price,
    )
    return (yield from send_option_order(state, body, account_number=spec.account_number))
