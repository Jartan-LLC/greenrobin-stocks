"""The transfer and unlink routines, each one checked POST through the request path.

Every check of an argument runs before the routine's first effect, so a refused argument
sends nothing. A transfer given an account number reads the account listing before its
POST, and sends nothing when the listing refuses the account. Each routine sends its POST
once; the request path sends it once more only after a 401, with the renewed session. None
logs or remembers anything. Only a transfer's timeout is caught, to say the money may have
moved.
"""

from decimal import Decimal
from typing import Literal
from uuid import uuid4

from greenrobin_stocks._accounts import check_account_number, list_accounts
from greenrobin_stocks._banking._bank_records import (
    RELATIONSHIPS_URL,
    TRANSFERS_URL,
    BankAccount,
    BankTransfer,
    check_bank_id,
    check_relationship_url,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._models.numeric_input import check_number, plain_decimal
from greenrobin_stocks._request import RequestTimeoutError, request

TIMEOUT_DETAIL = "the transfer may have been made: read the bank transfers before trying again"

Direction = Literal["deposit", "withdraw"]

# The places a transfer amount may have as written: whole cents.
MAX_PLACES = 2

UNLISTED_MESSAGE = (
    "account_number isn't one of the accounts Robinhood lists for this login, "
    "so its type can't be read"
)
IRA_MESSAGE = (
    "account_number names an IRA: transfers into or out of an IRA aren't supported, since "
    "they need contribution or distribution fields the library doesn't send"
)
UNTYPED_MESSAGE = (
    "account_number names an account whose type Robinhood didn't send, "
    "so it can't be shown not to be an IRA"
)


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


def check_transfer_account(state: ClientState, account_number: str) -> Routine[str]:
    """Return a checked account number once the listing shows it isn't an IRA, or raise.

    The listing is read afresh; the number passes only when it is listed and every listed
    account holding it has a type that isn't an IRA. An account Robinhood sends no type for,
    or a number the listing doesn't hold, is refused too, since neither can be shown not to
    be an IRA.

    Args:
        state: The client's state.
        account_number: The caller's ``account_number``, already checked.

    Returns:
        ``account_number``, unchanged.

    Raises:
        ValueError: The number isn't listed, or names an IRA or an account of no type.
    """
    accounts = yield from list_accounts(state)
    matching = [a for a in accounts if a.account_number == account_number]
    if not matching:
        raise ValueError(UNLISTED_MESSAGE)
    if any(a.is_ira for a in matching):
        raise ValueError(IRA_MESSAGE)
    if any(a.is_ira is None for a in matching):
        raise ValueError(UNTYPED_MESSAGE)
    return account_number


def transfer(
    state: ClientState,
    ach_relationship: object,
    amount: object,
    direction: Direction,
    *,
    account_number: object = None,
) -> Routine[BankTransfer | None]:
    """Send one deposit or withdrawal and return the record Robinhood sends back.

    Args:
        state: The client's state.
        ach_relationship: A linked bank account's URL.
        amount: The amount, a ``Decimal``, ``str`` or ``int``.
        direction: ``deposit`` or ``withdraw``.
        account_number: The brokerage account's number, sent as ``account_id`` once the
            listing shows it; ``None`` sends no ``account_id`` and reads nothing first.

    Returns:
        The transfer, or ``None`` when Robinhood sends no record.

    Raises:
        RequestTimeoutError: The POST timed out; its detail says the transfer may have been
            made. It chains nothing. A listing read that times out raises the request
            path's own, without that detail.
    """
    relationship = check_relationship_url(ach_relationship)
    value = checked_amount(amount)
    number = None if account_number is None else check_account_number(account_number)
    form = {
        "amount": plain_decimal(value),
        "direction": direction,
        "ach_relationship": relationship,
        "ref_id": str(uuid4()),
    }
    if number is not None:
        # Outside the try below: a listing read moves no money, so its timeout isn't rewrapped.
        yield from check_transfer_account(state, number)
        form["account_id"] = number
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
