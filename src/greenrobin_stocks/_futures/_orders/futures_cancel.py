"""The futures cancel: its URL and its routine, over the reads' account resolution.

The cancel is ``POST https://api.robinhood.com/ceres/v1/orders/{order_id}/cancel/`` with a
JSON body holding ``accountId``, the futures account's id, answered with an order in the
orders read's fields. It carries the header every futures request carries. Robinhood's
answers show no open set a cancel-all could read, so this module holds the cancel of one
order only. A reply it can't read as an order, or one with no ``orderId``, becomes a
request failure, since Robinhood may have cancelled the order.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._orders.errors import NoContractAccountError
from greenrobin_stocks._futures._reads import futures_routines
from greenrobin_stocks._futures._reads.accounts import CERES_URL, usable_account_id
from greenrobin_stocks._futures._reads.checks import checked_identifier
from greenrobin_stocks._futures._reads.futures_models import FuturesOrder
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError
from greenrobin_stocks._request.entries import Answer, exchange


def futures_cancel_url(order_id: str) -> str:
    """Return the URL that cancels the futures order ``order_id``, already checked."""
    return f"{CERES_URL}orders/{order_id}/cancel/"


def send_futures_cancel(state: ClientState, order_id: object) -> Routine[FuturesOrder | None]:
    """Cancel the login's futures order ``order_id`` with a POST, resent only after a 401.

    The id is checked before any request; the login's futures account is resolved next, and
    the cancel goes to the URL built from the id, with the account's id in the body. As
    ``request`` sends any hooked request, the POST is sent once more after a 401, and never
    again after a timeout, a lost connection or any other answer.

    Returns:
        The order Robinhood sends back, its ``orderId`` not compared with ``order_id``, or
        ``None`` for an answer with no body or an empty object.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: As ``checked_identifier`` raises it; nothing is sent.
        NoContractAccountError: The login has no futures account; nothing is sent after the
            accounts read.
        IncompleteResponseError: The futures account has no id; nothing is sent after the
            accounts read.
        UnexpectedResponseError: The 2xx answer isn't an order: it can't be read as one,
            chained from the ``UnreadableFieldError``, or holds no ``orderId``; the cancel
            may have been accepted, and ``status`` and ``body`` hold the answer. Also as
            ``request`` raises it.
        UnreadableFieldError: The futures account holds a value a field can't read; no
            cancel is sent.
    """
    checked = checked_identifier(order_id, "order_id")
    account = yield from futures_routines.resolve_futures_account(state)
    if account is None:
        raise NoContractAccountError(product=futures_routines.PRODUCT)
    body: dict[str, JSONValue] = {
        "accountId": usable_account_id(account.id, product=futures_routines.PRODUCT)
    }
    url = futures_cancel_url(checked)
    answer = yield from exchange(
        state,
        "POST",
        url,
        params=None,
        json=body,
        data=None,
        hooked=True,
        headers=futures_routines.HEADERS,
    )
    if answer.value is None or answer.value == {}:
        return None
    try:
        order = build(FuturesOrder, answer.value)
    except UnreadableFieldError as error:
        raise _not_an_order(url, answer, f"its reply can't be read: {error}") from error
    if order.orderId is None:
        raise _not_an_order(url, answer, "its reply holds no orderId")
    return order


def _not_an_order(url: str, answer: Answer, reason: str) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        method="POST",
        url=url,
        status=answer.status,
        body=answer.value,
        detail=f"the cancel may have been accepted, but {reason}",
    )
