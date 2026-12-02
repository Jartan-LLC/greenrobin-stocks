"""The transfer and unlink routines, each one checked POST through the request path.

Every check of an argument runs before the routine's first effect, so a refused argument
sends nothing. Neither routine logs or remembers anything. Each sends its POST through
``post``, whose docstring says which failures get a note, and reads the success reply with
``record_of_reply``, whose docstring gives the reply rule. ``check_transfer_account`` reads
the account listing before every transfer.
"""

from decimal import Decimal
from http import HTTPStatus
from typing import Literal, TypeVar
from uuid import uuid4

from greenrobin_stocks._accounts import (
    Account,
    check_account_number,
    default_entry,
    entry_number,
    list_account_entries,
    listed_entries,
)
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
from greenrobin_stocks._request import RequestFailedError, UnexpectedResponseError
from greenrobin_stocks._request.entries import Answer, exchange
from greenrobin_stocks._request.errors import unsent
from greenrobin_stocks._request.redaction import redacted_url

# Each outcome is a lowercase clause with no full stop: ``post`` capitalises it and adds
# one for its note, and ``_unreadable_reply`` puts it after a semicolon.
TRANSFER_OUTCOME = "the transfer may have been made: read the bank transfers before trying again"
UNLINK_OUTCOME = (
    "the account may have been unlinked: read the linked bank accounts before trying again"
)

_Record = TypeVar("_Record", BankTransfer, BankAccount)

Direction = Literal["deposit", "withdraw"]

# The places a transfer amount may have as written: whole cents.
MAX_PLACES = 2

IRA_MESSAGE = "account_number names an IRA: transfers into or out of an IRA aren't supported"
UNTYPED_MESSAGE = (
    "account_number names an account whose type Robinhood didn't send, "
    "so it can't be shown not to be an IRA"
)
DEFAULT_IRA_MESSAGE = (
    "the default account is an IRA: transfers into or out of an IRA aren't supported; "
    "pass account_number to name another"
)
DEFAULT_UNTYPED_MESSAGE = (
    "Robinhood didn't send the default account's type, so it can't be shown not to be an "
    "IRA; pass account_number to name another"
)


def check_amount(amount: object) -> Decimal:
    """Return a transfer amount's exact ``Decimal``, or raise before anything is sent.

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


def check_transfer_account(state: ClientState, account_number: str | None) -> Routine[str]:
    """Return the number to send, once a fresh read of the listing shows the account isn't an IRA.

    Without ``account_number`` the account is the default; with it, every listed entry
    holding the number, matched as ``listed_entries`` matches. Each of those entries must
    have a type that isn't an IRA; an untyped account can't be shown not to be one. Only
    those entries are built.

    Args:
        state: The client's state.
        account_number: The caller's ``account_number``, already checked, or ``None`` for
            the default account.

    Returns:
        The account's number in the listing's spelling.

    Raises:
        DefaultAccountError: Without ``account_number``, the listing gives no single default.
        ValueError: The number isn't listed, or matches two listed spellings only when letter
            case is ignored, or the account is an IRA or of no type.
        UnreadableFieldError: A listed entry isn't an object, or, without ``account_number``,
            has an ``is_default`` that can't be read, or, given it, has an ``account_number``
            that isn't a string; or the default has no number or one that isn't ASCII letters
            and digits; or a chosen entry holds a value its model can't read.
        UnexpectedResponseError: A page of the listing isn't a page of results, or links off
            Robinhood's hosts.
    """
    entries = yield from list_account_entries(state)
    if account_number is None:
        chosen = (default_entry(entries),)
        ira_message, untyped_message = DEFAULT_IRA_MESSAGE, DEFAULT_UNTYPED_MESSAGE
    else:
        chosen = listed_entries(entries, account_number)
        ira_message, untyped_message = IRA_MESSAGE, UNTYPED_MESSAGE
    accounts = [build(Account, entry) for entry in chosen]
    if any(a.is_ira for a in accounts):
        raise ValueError(ira_message)
    if any(a.is_ira is None for a in accounts):
        raise ValueError(untyped_message)
    return entry_number(chosen[0])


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
        account_number: The brokerage account's number, or ``None`` for the default account;
            the account's number is sent as ``account_id`` once the listing shows it isn't
            an IRA.

    Returns:
        The transfer, or ``None`` when Robinhood sends no record.

    Raises:
        TypeError: ``ach_relationship``, ``amount`` or ``account_number`` is of a type its
            check refuses; nothing is sent.
        ValueError: The value of ``ach_relationship``, ``amount`` or ``account_number`` is
            refused, with nothing sent; or, after the listing read, as
            ``check_transfer_account`` raises it.
        DefaultAccountError: As ``check_transfer_account`` raises it.
        UnreadableFieldError: As ``check_transfer_account`` raises it.
        RequestFailedError: The POST failed; one Robinhood may have acted on carries the
            note ``post`` adds. A failed listing read raises the request path's own, with
            no note.
        UnexpectedResponseError: A page of the account listing isn't a page of results, or
            links off Robinhood's hosts; or the success reply isn't a JSON object, holds a
            value a field can't read, or has no id, and its detail says the transfer may have
            been made.
    """
    relationship = check_relationship_url(ach_relationship)
    value = check_amount(amount)
    number = None if account_number is None else check_account_number(account_number)
    form = {
        "amount": plain_decimal(value),
        "direction": direction,
        "ach_relationship": relationship,
        "ref_id": str(uuid4()),
    }
    # It isn't confirmed that Robinhood reads account_id; the deposit and withdrawal
    # docstrings say what happens if it doesn't.
    form["account_id"] = yield from check_transfer_account(state, number)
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
        if error.url == redacted_url(url) and not unsent(error) and not refused:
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

    Robinhood may have acted on the POST, so an unreadable reply raises
    ``UnexpectedResponseError``, a ``RequestFailedError`` that callers already check before
    trying again, rather than ``UnreadableFieldError``. A JSON object with no id, such as an
    error message sent with a success status, is refused too.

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
