"""The futures cancel: its URL and its routine, over the reads' account resolution.

The cancel is ``POST https://api.robinhood.com/ceres/v1/orders/{order_id}/cancel/`` with a
JSON body holding ``accountId``, the futures account's id, answered with an order in the
orders read's fields. It goes through ``futures_requests``' POST, which carries the futures
header. Robinhood's answers show no open set a cancel-all could read, so this module holds the
cancel of one order only. It checks the id, sends the POST and reads the reply as the other
order areas' single cancels do, through ``_orders``.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._orders.errors import NoContractAccountError
from greenrobin_stocks._futures._reads.accounts import CERES_URL, required_account_id
from greenrobin_stocks._futures._reads.futures_models import FuturesOrder
from greenrobin_stocks._futures._reads.futures_requests import (
    PRODUCT,
    futures_post,
    resolve_futures_account,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._orders.cancels import noted_cancel
from greenrobin_stocks._orders.ids import check_order_id
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._request.entries import Answer, reply_record


def futures_cancel_url(order_id: str) -> str:
    """Return the URL that cancels the futures order ``order_id``, already checked."""
    return f"{CERES_URL}orders/{order_id}/cancel/"


def send_futures_cancel(state: ClientState, order_id: object) -> Routine[FuturesOrder | None]:
    """Cancel the login's futures order ``order_id`` with a POST, resent only after a 401.

    Returns:
        The order Robinhood sends back, its ``order_id`` not compared with the argument, or
        ``None`` for an answer with no body or an empty object.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: As ``check_order_id`` raises it; nothing is sent.
        NoContractAccountError: The login has no futures account; nothing is sent after the
            accounts read.
        MultipleProductAccountsError: The login has more than one futures account; nothing
            is sent after the accounts read.
        IncompleteResponseError: The futures account has no id; nothing is sent after the
            accounts read.
        RequestFailedError: The cancel failed; only a 401 resends it. Once the POST was sent,
            every failure carries the note that the cancel may have been accepted, except a 4xx
            refusal other than a 408 or a 409. Also as ``request`` raises it.
        UnexpectedResponseError: As ``resolve_futures_account`` raises it, before any cancel
            is sent; or as ``cancel_reply`` raises it, with no note.
        UnreadableFieldError: The futures account holds a value a field can't read; no
            cancel is sent.
    """
    checked = check_order_id(order_id)
    account = yield from resolve_futures_account(state)
    if account is None:
        raise NoContractAccountError(product=PRODUCT)
    body: dict[str, JSONValue] = {"accountId": required_account_id(account.id, product=PRODUCT)}
    url = futures_cancel_url(checked)
    return (yield from noted_cancel(futures_post(state, url, json=body), url, _order_of_reply))


def _order_of_reply(answer: Answer, *, url: str, outcome: str) -> FuturesOrder:
    return reply_record(
        answer,
        lambda value: build(FuturesOrder, value),
        lambda order: order.order_id,
        url=url,
        record="an order",
        outcome=outcome,
    )
