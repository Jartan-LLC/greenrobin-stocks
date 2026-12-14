"""Synthetic futures cancel payloads in the shape of Robinhood's cancel answer.

Every id and value is made up. The cancel is ``POST
https://api.robinhood.com/ceres/v1/orders/{order_id}/cancel/`` with a JSON body holding
``accountId``, the futures account's id; its answer is an order, read with the orders
read's field names. The order and account builders are the reads' own
(``tests/futures/fixtures/futures_payloads.py``).
"""

from typing import Any

from tests.futures.fixtures.futures_payloads import API, ORDER_ID, order

# The request path names a URL with the order id redacted and the endpoint word ``v1`` kept.
REDACTED_CANCEL_URL = f"{API}/ceres/v1/orders/{{id}}/cancel/"

# A refusal's body: no known answer shows one, so this is a made-up shape.
REFUSAL: dict[str, Any] = {"detail": "Synthetic: this order can't be cancelled."}


def cancel_url(order_id: str = ORDER_ID) -> str:
    """The cancel endpoint for ``order_id``."""
    return f"{API}/ceres/v1/orders/{order_id}/cancel/"


def cancelled_order(order_id: str = ORDER_ID, **fields: Any) -> dict[str, Any]:
    """A cancel's answer: an order in the orders read's keys, its state the cancel's."""
    return order(order_id, orderState="PENDING_CANCELLED", filledQuantity="0", **fields)
