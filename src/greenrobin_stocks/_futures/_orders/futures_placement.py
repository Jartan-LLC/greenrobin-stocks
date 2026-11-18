"""The futures cancel: its URL and its routine, over the reads' account resolution (LI-002).

The cancel rests on the ``#### cancel one`` entry under ``## Futures`` of
``specs/release-4.0.0/futures-and-event-contracts.md``: ``POST
https://api.robinhood.com/ceres/v1/orders/{order_id}/cancel/`` with a JSON body holding
``accountId``, the futures account's id, answered with an order in the orders read's
fields. It carries the header every futures request carries. The finding shows no order
the library can check against a tick and a step, and no open set a cancel-all could read,
so this module holds the cancel of one order only.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._futures._orders.checks import check_order_identifier
from greenrobin_stocks._futures._orders.errors import NoContractAccountError
from greenrobin_stocks._futures._reads.errors import account_path_id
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
    return f"https://api.robinhood.com/ceres/v1/orders/{order_id}/cancel/"


def send_futures_cancel(state: ClientState, order_id: object) -> Routine[FuturesOrder | None]:
    """Cancel the login's futures order ``order_id`` with one POST, never resent.

    The id is checked before any request; the login's futures account is resolved next, and
    the cancel goes to the URL built from the id, with the account's id in the body.

    Returns:
        The order Robinhood sends back, or ``None`` for an answer with no body or an empty
        object.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: ``order_id`` is empty once trimmed, holds ``/``, ``?`` or ``#``, or is
            ``.`` or ``..``; nothing is sent.
        NoContractAccountError: The login has no futures account; nothing is sent after the
            accounts read.
        UnexpectedResponseError: The futures account has no id; nothing is sent after the
            accounts read. Also as ``request`` raises it.
        UnreadableFieldError: The answer isn't an order object, or holds a value a field
            can't read.
    """
    checked = check_order_identifier(order_id)
    account = yield from resolve_futures_account(state)
    if account is None:
        raise NoContractAccountError(product=PRODUCT)
    body: dict[str, JSONValue] = {"accountId": account_path_id(account.id, product=PRODUCT)}
    answer = yield from request(
        state, "POST", futures_cancel_url(checked), json=body, headers=HEADERS
    )
    if answer is None or answer == {}:
        return None
    return build(FuturesOrder, answer)
