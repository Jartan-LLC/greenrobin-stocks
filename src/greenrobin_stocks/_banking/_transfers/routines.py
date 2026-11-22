"""The transfer and unlink routines, each one checked POST through the request path.

Every check of an argument runs before the routine's first effect, so a refused argument
sends nothing. A transfer given an account number reads the account listing before its
POST, and sends nothing when the listing refuses the account. Only the account the number
names is read into a model, so another listed account the model can't read doesn't stop the
transfer. Each routine sends its POST once, through ``post``; the request path sends it
once more only after a 401, with the renewed session. Neither routine logs or remembers
anything. ``post`` adds a note to a failure of the POST that Robinhood may have acted on,
saying what to read before trying again. A success reply is read with ``record_of_reply``,
the order replies' rule: one that holds no record with an id raises
``UnexpectedResponseError``, since Robinhood may have acted on the POST.
"""

from decimal import Decimal
from http import HTTPStatus
from typing import Literal, TypeVar
from uuid import uuid4

from greenrobin_stocks._accounts import Account, check_account_number, list_account_entries
from greenrobin_stocks._banking._bank_records import (
    RELATIONSHIPS_URL,
    TRANSFERS_URL,
    BankAccount,
    BankTransfer,
    check_bank_id,
    check_relationship_url,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._models.numeric_input import check_number, plain_decimal
from greenrobin_stocks._request import JSONValue, RequestFailedError, UnexpectedResponseError
from greenrobin_stocks._request.entries import Answer, exchange
from greenrobin_stocks._request.errors import unsent
from greenrobin_stocks._request.redaction import redact_url

TRANSFER_OUTCOME = "the transfer may have been made: read the bank transfers before trying again"
UNLINK_OUTCOME = (
    "the account may have been unlinked: read the linked bank accounts before trying again"
)

_Record = TypeVar("_Record", BankTransfer, BankAccount)

Direction = Literal["deposit", "withdraw"]

# The places a transfer amount may have as written: whole cents.
MAX_PLACES = 2

UNLISTED_MESSAGE = (
    "account_number isn't one of the accounts Robinhood lists for this login, "
    "so its type can't be read"
)
IRA_MESSAGE = "account_number names an IRA: transfers into or out of an IRA aren't supported"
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


def check_transfer_account(state: ClientState, account_number: str) -> Routine[None]:
    """Return once the listing shows ``account_number`` isn't an IRA, or raise.

    The listing is read afresh; the number passes only when it is listed and every listed
    account holding it has a type that isn't an IRA. An account Robinhood sends no type for,
    or a number the listing doesn't hold, is refused too, since neither can be shown not to
    be an IRA. Only the accounts holding the number are read into models. Every entry's
    ``account_number`` is read strictly, so an entry that isn't an object or whose number
    isn't a string raises rather than being skipped unread.

    Args:
        state: The client's state.
        account_number: The caller's ``account_number``, already checked.

    Raises:
        ValueError: The number isn't listed, or names an IRA or an account of no type.
        UnreadableFieldError: A listed entry isn't an object, or its ``account_number``
            isn't a string, or an account holding the number holds a value its model
            can't read.
    """
    entries = yield from list_account_entries(state)
    matching = [
        build(Account, entry) for entry in entries if listed_number(entry) == account_number
    ]
    if not matching:
        raise ValueError(UNLISTED_MESSAGE)
    if any(a.is_ira for a in matching):
        raise ValueError(IRA_MESSAGE)
    if any(a.is_ira is None for a in matching):
        raise ValueError(UNTYPED_MESSAGE)


def listed_number(entry: JSONValue) -> str | None:
    """Read one listing entry's ``account_number`` as ``Account`` reads it, building nothing.

    Raises:
        UnreadableFieldError: ``entry`` isn't an object, or its number isn't a string; with
            the message ``Account`` gives.
    """
    if not isinstance(entry, dict):
        msg = "Account: expected a JSON object"
        raise UnreadableFieldError(msg)
    number = entry.get("account_number")
    if number is None or isinstance(number, str):
        return number
    msg = "Account.account_number: expected a string"
    raise UnreadableFieldError(msg)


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
        RequestFailedError: The POST failed; one Robinhood may have acted on carries the
            note ``post`` adds. A failed listing read raises the request path's own, with
            no note.
        UnexpectedResponseError: The success reply isn't a JSON object, holds a value a
            field can't read, or has no id; its detail says the transfer may have been made.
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
        yield from check_transfer_account(state, number)
        form["account_id"] = number
    answer = yield from post(state, TRANSFERS_URL, form, outcome=TRANSFER_OUTCOME)
    return record_of_reply(BankTransfer, answer, url=TRANSFERS_URL, outcome=TRANSFER_OUTCOME)


def post(
    state: ClientState, url: str, form: dict[str, str] | None, *, outcome: str
) -> Routine[Answer]:
    """Send one hooked POST and return its judged answer.

    A failure of this POST that Robinhood may have acted on gets ``outcome`` as a note and
    propagates unchanged otherwise: its kind, status and body stay the request path's. That
    is every failure once the POST reached Robinhood but a refusal with a 4xx status. A
    failure before the connection was made gets no note, and nor does a failure of a request
    the session hook sends, such as a session renewal: the POST either wasn't sent yet or was
    answered 401.

    Args:
        state: The client's state.
        url: The URL to POST to.
        form: The form to send, or ``None`` to send no body.
        outcome: What Robinhood may have done and what to read before trying again.

    Raises:
        RequestFailedError: The request path's, unchanged but for the note.
    """
    try:
        return (
            yield from exchange(state, "POST", url, params=None, json=None, data=form, hooked=True)
        )
    except RequestFailedError as error:
        refused = (
            error.status is not None
            and HTTPStatus.BAD_REQUEST <= error.status < HTTPStatus.INTERNAL_SERVER_ERROR
        )
        if error.url == redact_url(url) and not unsent(error) and not refused:
            error.add_note(f"{outcome[:1].upper()}{outcome[1:]}.")
        raise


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

    Raises:
        RequestFailedError: The POST failed; one Robinhood may have acted on carries the
            note ``post`` adds.
        UnexpectedResponseError: The success reply isn't a JSON object, holds a value a
            field can't read, or has no id; its detail says the account may have been
            unlinked.
    """
    url = unlink_url(check_bank_id(bank_id))
    answer = yield from post(state, url, None, outcome=UNLINK_OUTCOME)
    return record_of_reply(BankAccount, answer, url=url, outcome=UNLINK_OUTCOME)


def record_of_reply(
    model: type[_Record], answer: Answer, *, url: str, outcome: str
) -> _Record | None:
    """Read the success reply to a transfer's or an unlink's POST as a record with an id.

    Robinhood may have acted on the POST, so a reply that isn't one is a request failure,
    which a caller handling ``RequestFailedError`` already checks before trying again, and
    not an ``UnreadableFieldError``. A JSON object with no id, such as an error message sent
    with a success status, reads as a record whose fields are all ``None``; it isn't one, so
    it is refused too.

    Args:
        model: ``BankTransfer`` or ``BankAccount``.
        answer: The POST's judged answer.
        url: The URL the POST was sent to.
        outcome: What Robinhood may have done and what to read before trying again, ending
            the error's message.

    Returns:
        The record the reply holds, or ``None`` when the reply has no body.

    Raises:
        UnexpectedResponseError: The reply isn't a JSON object, holds a value a field can't
            read, or has no id; ``status`` and ``body`` are the reply's.
    """
    if answer.value is None:
        return None
    try:
        record = build(model, answer.value)
    except UnreadableFieldError as error:
        raise _unreadable_reply(model, answer, url, outcome, str(error)) from error
    if not record.id:
        raise _unreadable_reply(model, answer, url, outcome, "it has no id")
    return record


def _unreadable_reply(
    model: type[_Record], answer: Answer, url: str, outcome: str, reason: str
) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        method="POST",
        url=url,
        status=answer.status,
        body=answer.value,
        detail=f"the reply can't be read as a {model.__name__} ({reason}); {outcome}",
    )
