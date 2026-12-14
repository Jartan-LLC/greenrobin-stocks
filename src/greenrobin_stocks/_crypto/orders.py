"""The app crypto orders endpoint's URLs, its order-id check and its reply reader.

Placement and history share them: the URL of the orders endpoint, the URLs of one order and
of its cancel, the check of an order id before it goes in a URL, and the reader of a reply to
an order's or a cancel's POST.
"""

from greenrobin_stocks._crypto.models import CryptoOrder
from greenrobin_stocks._models.base import build
from greenrobin_stocks._orders.ids import (
    check_order_id as check_order_id,  # noqa: PLC0414 -- re-exported, history's id check
)
from greenrobin_stocks._request.entries import Answer, reply_record

ORDERS_URL = "https://nummus.robinhood.com/orders/"


def order_url(order_id: str) -> str:
    """Return the URL of the order ``order_id``."""
    return f"{ORDERS_URL}{order_id}/"


def order_cancel_url(order_id: str) -> str:
    """Return the URL that cancels the order ``order_id``."""
    return f"{ORDERS_URL}{order_id}/cancel/"


def order_of_reply(answer: Answer, *, url: str, outcome: str) -> CryptoOrder:
    """Read the reply to an order's or a cancel's POST as an order with an id.

    It reads it with ``reply_record``, whose docstring gives the rule; a caller that returns
    ``None`` for a reply with no body decides that first.

    Args:
        answer: The POST's answer.
        url: The URL the POST was sent to.
        outcome: What Robinhood may have done and what to read before trying again, ending
            the error's message.

    Raises:
        UnexpectedResponseError: The reply has no body, isn't a JSON object, holds a value a
            field can't read, or has no order id; ``body`` holds the reply as received.
    """
    return reply_record(
        answer,
        lambda value: build(CryptoOrder, value),
        lambda order: order.id,
        url=url,
        record="an order",
        outcome=outcome,
    )
