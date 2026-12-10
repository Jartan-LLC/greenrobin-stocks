"""The transfer and unlink routines, each one checked POST through the request path.

Every check of an argument runs before the routine's first effect, so a refused argument
sends nothing. Neither routine logs or remembers anything. Each sends its POST through
``post``, whose docstring says which failures get a note, and reads the success reply with
``record_of_reply``, whose docstring gives the reply rule. ``check_transfer_account`` reads
the account listing before every transfer.
"""

from collections.abc import Sequence
from http import HTTPStatus
from typing import Literal, TypeVar
from uuid import uuid4

from greenrobin_stocks._accounts import (
    DefaultAccountError,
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
    check_amount,
    check_bank_id,
    check_relationship_url,
    refuse_ira,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._models.numeric_input import plain_decimal
from greenrobin_stocks._request import JSONValue, RequestFailedError, UnexpectedResponseError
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

IRA_MESSAGE = "account_number names an IRA: transfers into or out of an IRA aren't supported"
UNTYPED_MESSAGE = (
    "account_number names an account whose type Robinhood didn't send, "
    "so it can't be shown not to be an IRA"
)
DEFAULT_IRA_MESSAGE = (
    "the default account is an IRA: transfers into or out of an IRA aren't supported, and a "
    "bank deposit or withdrawal can only use the default account"
)
DEFAULT_UNTYPED_MESSAGE = (
    "Robinhood didn't send the default account's type, so it can't be shown not to be an "
    "IRA; a bank deposit or withdrawal can only use the default account"
)
NOT_DEFAULT_MESSAGE = (
    "account_number names an account other than the default, and a bank deposit or "
    "withdrawal can only use the default account"
)
DEFAULT_NOTE = (
    "A bank deposit or withdrawal can only use the default account, so none can be made "
    "until the listing has a single default account, whatever account_number is passed."
)


def check_transfer_account(state: ClientState, account_number: str | None) -> Routine[str]:
    """Return the default's number, once a fresh read of the listing shows it isn't an IRA.

    Without ``account_number`` the account is the default; with it, every listed entry
    holding the number, matched as ``listed_entries`` matches, and the number must name the
    default. Each of those entries must have a type that isn't an IRA; an untyped account
    can't be shown not to be one. Only those entries are built.

    Args:
        state: The client's state.
        account_number: The caller's ``account_number``, already checked, or ``None`` for
            the default account.

    Returns:
        The account's number in the listing's spelling.

    Raises:
        DefaultAccountError: The listing gives no single default; it carries
            ``DEFAULT_NOTE``. Given ``account_number``, only once the number has passed the
            ``ValueError`` checks for an unlisted number, a letter-case match, an IRA and an
            untyped account, which run first.
        ValueError: The number isn't listed, or matches two listed spellings only when letter
            case is ignored, or the account is an IRA or of no type, or the number names an
            account other than the default.
        UnreadableFieldError: A listed entry isn't an object, or, with several listed, has an
            ``is_default`` that can't be read, or, given ``account_number``, has an
            ``account_number`` that isn't a string; or the default has no number or one that
            isn't ASCII letters and digits; or a chosen entry holds a value its model can't
            read.
        UnexpectedResponseError: A page of the listing isn't a page of results, or links off
            Robinhood's hosts.
    """
    entries = yield from list_account_entries(state)
    if account_number is None:
        default = transfer_default(entries)
        refuse_ira(
            (default,), ira_message=DEFAULT_IRA_MESSAGE, untyped_message=DEFAULT_UNTYPED_MESSAGE
        )
        return entry_number(default)
    chosen = listed_entries(entries, account_number)
    refuse_ira(chosen, ira_message=IRA_MESSAGE, untyped_message=UNTYPED_MESSAGE)
    refuse_other_than_default(entries, chosen)
    return entry_number(chosen[0])


def transfer_default(entries: Sequence[JSONValue]) -> JSONValue:
    """Return the default's entry as ``default_entry`` does, for a bank transfer.

    Args:
        entries: Every entry of the listing, as received.

    Returns:
        The default's entry, unchanged and unbuilt.

    Raises:
        DefaultAccountError: The listing gives no single default; it carries
            ``DEFAULT_NOTE``, since passing ``account_number`` doesn't help here.
        UnreadableFieldError: As ``default_entry`` raises it.
    """
    try:
        return default_entry(entries)
    except DefaultAccountError as error:
        error.add_note(DEFAULT_NOTE)
        raise


def refuse_other_than_default(entries: Sequence[JSONValue], chosen: Sequence[JSONValue]) -> None:
    """Refuse a given number unless its entries hold the default's, as ``default_entry`` gives it.

    Robinhood recorded every live bank transfer checked up to 2026-12-08 against the default
    account, whichever account it named (the limitations page gives the evidence), so only the
    default can be named.

    Args:
        entries: Every entry of the listing, as received.
        chosen: The entries holding the given number, as ``listed_entries`` returns them.

    Raises:
        DefaultAccountError: As ``transfer_default`` raises it.
        ValueError: ``chosen`` doesn't hold the default's entry.
        UnreadableFieldError: With several listed, an entry isn't a JSON object, or its
            ``is_default`` isn't a boolean, null or ``""``.
    """
    default = transfer_default(entries)
    if not any(entry is default for entry in chosen):
        raise ValueError(NOT_DEFAULT_MESSAGE)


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
        account_number: The brokerage account's number, which must name the default
            account, or ``None`` for the default account; the default's number is sent as
            ``account_id`` once the listing shows it isn't an IRA.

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
