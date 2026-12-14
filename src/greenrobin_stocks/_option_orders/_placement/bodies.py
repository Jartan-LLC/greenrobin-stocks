"""The option-order request body: one builder for single-leg orders and spreads.

The body holds the account URL, the direction, the time in force, the legs, the order type
and trigger, the prices given, the quantity, both override flags set to ``false`` and a fresh
``ref_id``. Every number the caller gave is written by ``plain_decimal`` from its checked
value, as the caller wrote it, and never rounded; ``ratio_quantity`` is a JSON integer. The
builder checks nothing: the caller of it has already checked every value, and chosen
``order_type``, ``trigger`` and the prices to match.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from greenrobin_stocks._inputs.numeric_input import plain_decimal
from greenrobin_stocks._option_orders._placement.checks import Side
from greenrobin_stocks._request import JSONValue


@dataclass(frozen=True, slots=True)
class OrderLeg:
    """One leg of an option order body.

    Attributes:
        position_effect: ``"open"`` or ``"close"``.
        side: Which way the leg trades.
        ratio_quantity: How many contracts of this leg one unit of the order holds.
        option: The URL of the option the lookup found.
    """

    position_effect: str
    side: Side
    ratio_quantity: int
    option: str


def new_ref_id() -> str:
    """Make the fresh ``ref_id`` of one order: a random UUID4, as a string.

    Returns:
        A new UUID4 in its hyphenated form.
    """
    return str(uuid.uuid4())


def build_order_body(  # noqa: PLR0913 -- one argument per order body field
    *,
    account_url: str,
    direction: str,
    time_in_force: str,
    legs: Sequence[OrderLeg],
    order_type: Literal["limit", "market"],
    trigger: Literal["immediate", "stop"],
    quantity: Decimal,
    price: Decimal | None = None,
    stop_price: Decimal | None = None,
) -> dict[str, JSONValue]:
    """Write the JSON body of one option order, a new ``dict`` each call.

    Args:
        account_url: The resolved account's URL.
        direction: ``"credit"`` or ``"debit"``.
        time_in_force: The checked time in force.
        legs: The legs, in the order they are sent.
        order_type: ``"limit"`` or ``"market"``.
        trigger: ``"immediate"``, or ``"stop"`` for a stop-limit order.
        quantity: The checked number of contracts, or of spreads for a spread.
        price: The limit price; ``None`` leaves the field out, as for a market order.
        stop_price: The stop price; ``None`` leaves the field out.

    Returns:
        The body, with a fresh ``ref_id``.
    """
    body: dict[str, JSONValue] = {
        "account": account_url,
        "direction": direction,
        "time_in_force": time_in_force,
        "legs": [
            {
                "position_effect": leg.position_effect,
                "side": leg.side,
                "ratio_quantity": leg.ratio_quantity,
                "option": leg.option,
            }
            for leg in legs
        ],
        "type": order_type,
        "trigger": trigger,
    }
    if price is not None:
        body["price"] = plain_decimal(price)
    if stop_price is not None:
        body["stop_price"] = plain_decimal(stop_price)
    body["quantity"] = plain_decimal(quantity)
    body["override_day_trade_checks"] = False
    body["override_dtbp_checks"] = False
    body["ref_id"] = new_ref_id()
    return body
