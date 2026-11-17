"""The transfer and unlink routines, each one checked POST through the request path.

Every check runs before the routine's first effect, so a refused call sends nothing. Each
routine sends one POST and never sends it again; none logs, retries, reads state or
remembers anything. Only a transfer's timeout is caught, to say the money may have moved.
"""

from decimal import Decimal
from typing import Literal
from uuid import uuid4

from greenrobin_stocks._banking._bank_records import (
    RELATIONSHIPS_URL,
    BankAccount,
    BankTransfer,
    check_bank_id,
    check_relationship_url,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._models.numeric_input import check_number, plain_decimal
from greenrobin_stocks._request import RequestTimeoutError, request

TRANSFERS_URL = "https://api.robinhood.com/ach/transfers/"
TIMEOUT_DETAIL = "the transfer may have been made: read the bank transfers before trying again"

Direction = Literal["deposit", "withdraw"]

# The places a transfer amount may have as written: whole cents.
MAX_PLACES = 2


def checked_amount(amount: object) -> Decimal:
    """Return a transfer amount as the caller wrote it, or raise before anything is sent.

    The places are read from the value's exponent, never by rounding, so the caller's
    decimal context can't change the answer.

    Raises:
        TypeError: The numeric-input rule refuses the type.
        ValueError: The numeric-input rule refuses the value, or the amount isn't greater
            than zero, or it has more than two decimal places as written.
    """
    value = check_number(amount, "amount")
    if not value > 0:
        raise ValueError("amount must be greater than zero")
    # Finite by the rule, so the exponent is an int.
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -MAX_PLACES:
        raise ValueError(
            "amount takes at most two decimal places as written; the library doesn't round it"
        )
    return value


def transfer(
    state: ClientState, ach_relationship: object, amount: object, direction: Direction
) -> Routine[BankTransfer | None]:
    """Send one deposit or withdrawal and return the record Robinhood sends back.

    Args:
        state: The client's state.
        ach_relationship: A linked bank account's URL.
        amount: The amount, a ``Decimal``, ``str`` or ``int``.
        direction: ``deposit`` or ``withdraw``.

    Returns:
        The transfer, or ``None`` when Robinhood sends no record.

    Raises:
        RequestTimeoutError: The POST timed out; its detail says the transfer may have been
            made. It chains nothing.
    """
    relationship = check_relationship_url(ach_relationship)
    value = checked_amount(amount)
    form = {
        "amount": plain_decimal(value),
        "direction": direction,
        "ach_relationship": relationship,
        "ref_id": str(uuid4()),
    }
    try:
        reply = yield from request(state, "POST", TRANSFERS_URL, data=form)
    except RequestTimeoutError as caught:
        timed_out = caught
    else:
        return None if reply is None else build(BankTransfer, reply)
    # Raised outside the handler, so the request path's exception isn't chained.
    raise RequestTimeoutError(method=timed_out.method, url=timed_out.url, detail=TIMEOUT_DETAIL)


def unlink_url(bank_id: str) -> str:
    """The unlink URL of one linked bank account."""
    return f"{RELATIONSHIPS_URL}{bank_id}/unlink/"


def unlink(state: ClientState, bank_id: object) -> Routine[BankAccount | None]:
    """Unlink one bank account with a body-less POST and return the record sent back.

    Args:
        state: The client's state.
        bank_id: The linked bank account's id.

    Returns:
        The bank account, or ``None`` when Robinhood sends no record.
    """
    checked = check_bank_id(bank_id)
    reply = yield from request(state, "POST", unlink_url(checked))
    return None if reply is None else build(BankAccount, reply)
