"""The futures cancel: its URL and its routine, over the reads' account resolution.

The cancel is ``POST https://api.robinhood.com/ceres/v1/orders/{order_id}/cancel/`` with a
JSON body holding ``accountId``, the futures account's id, answered with an order in the
orders read's fields. It carries the header every futures request carries. Robinhood's
answers show no open set a cancel-all could read, so this module holds the cancel of one
order only.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._orders.errors import NoContractAccountError
from greenrobin_stocks._futures._reads.accounts import CERES_URL, usable_account_id
from greenrobin_stocks._futures._reads.checks import checked_identifier
from greenrobin_stocks._futures._reads.futures_models import FuturesOrder
from greenrobin_stocks._futures._reads.futures_routines import (
    HEADERS,
    PRODUCT,
    resolve_futures_account,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import JSONValue, request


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
        The order Robinhood sends back, or ``None`` for an answer with no body or an empty
        object.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: ``order_id`` is empty once trimmed, holds ``/``, ``?``, ``#``, ``,`` or ``%``,
            or is ``.`` or ``..``; nothing is sent.
        NoContractAccountError: The login has no futures account; nothing is sent after the
            accounts read.
        UnexpectedResponseError: The futures account has no id; nothing is sent after the
            accounts read. Also as ``request`` raises it.
        UnreadableFieldError: The answer isn't an order object, or holds a value a field
            can't read; also the futures account's, with no cancel sent.
    """
    checked = checked_identifier(order_id, "order_id")
    account = yield from resolve_futures_account(state)
    if account is None:
        raise NoContractAccountError(product=PRODUCT)
    body: dict[str, JSONValue] = {"accountId": usable_account_id(account.id, product=PRODUCT)}
    answer = yield from request(
        state, "POST", futures_cancel_url(checked), json=body, headers=HEADERS
    )
    if answer is None or answer == {}:
        return None
    return build(FuturesOrder, answer)
