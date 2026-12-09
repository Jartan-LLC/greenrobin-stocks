"""Whether a failed write is known to have changed nothing: the gate's safety rule.

An order or transfer request that failed after its approval may have been taken unless
Robinhood refused it or the send never connected. A 408 or 409 may answer a request
Robinhood took, and a 401 or 429 refuses the caller rather than the request.
"""

from http import HTTPStatus

from greenrobin_stocks import (
    RequestFailedError,
    RequestRefusedError,
)
from greenrobin_stocks._request.errors import unsent


def is_refusal(exc: BaseException) -> bool:
    """Tell whether a write failed on Robinhood's refusal, which shows nothing was made.

    The one rule for every order and transfer: a 408 or 409 may answer a request Robinhood
    took, so an order answered so may be open and a transfer may have moved money.

    Args:
        exc: What the call raised.

    Returns:
        ``True`` for a ``RequestRefusedError`` whose status is from 400 to 499, other than 408
        and 409.
    """
    status = exc.status if isinstance(exc, RequestRefusedError) else None
    if status in {HTTPStatus.REQUEST_TIMEOUT, HTTPStatus.CONFLICT}:
        return False
    return (
        status is not None and HTTPStatus.BAD_REQUEST <= status < HTTPStatus.INTERNAL_SERVER_ERROR
    )


def refuses_the_request(exc: BaseException) -> bool:
    """Tell whether Robinhood's refusal is about the request itself, so it can answer a step.

    A 401 refuses the caller's session or keys and a 429 the caller's rate: neither says
    anything about the order or transfer sent.

    Args:
        exc: What the call raised.

    Returns:
        ``True`` for a refusal (:func:`is_refusal`) other than 401 and 429.
    """
    status = exc.status if isinstance(exc, RequestRefusedError) else None
    return is_refusal(exc) and status not in {HTTPStatus.UNAUTHORIZED, HTTPStatus.TOO_MANY_REQUESTS}


def sent_nothing(exc: BaseException) -> bool:
    """Tell whether a failed order or account write is known to have changed nothing.

    Args:
        exc: What the call raised after its request was approved.

    Returns:
        ``True`` for a 4xx refusal (:func:`is_refusal`) or a send that never connected.
    """
    # A 5xx, 503 included, can come from a gateway after Robinhood took the request, and a
    # timeout, a broken connection or an unreadable answer may follow one it took.
    return is_refusal(exc) or (isinstance(exc, RequestFailedError) and unsent(exc))
