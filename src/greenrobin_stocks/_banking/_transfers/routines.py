"""The transfer and unlink routines, each one checked POST through the request path.

Every check of an argument runs before the routine's first effect, so a refused argument
sends nothing. Neither routine logs or remembers anything. A transfer sends its POST through
``post_with_ref_id``, which carries its ``ref_id`` on every error the transfer may have been
made after, and an unlink through ``post_noting_outcome``; their docstrings say which failures
get a note. A transfer reads its success reply with ``_bank_record``, which raises for one with
no body; an unlink reads its reply with ``record_of_reply``, which returns ``None`` for one.
``check_transfer_account`` reads the account listing before every transfer, and a transfer's
reply naming another account than the one sent raises
(``_bank_records.names_another_account``).
"""

from collections.abc import Mapping, Sequence
from typing import Literal, TypeVar

from greenrobin_stocks._accounts import (
    DefaultAccountError,
    account_url_segment,
    check_account_number,
    default_entry,
    entry_number,
    list_account_entries,
    listed_entries,
)
from greenrobin_stocks._banking._bank_records import (
    ANOTHER_ACCOUNT_REASON,
    RELATIONSHIPS_URL,
    TRANSFERS_URL,
    BankAccount,
    BankTransfer,
    check_amount,
    check_bank_id,
    check_relationship_url,
    names_another_account,
    refusal_messages,
    refuse_ira,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._inputs.numeric_input import plain_decimal
from greenrobin_stocks._models.base import build
from greenrobin_stocks._orders.ids import check_ref_id
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._request.entries import (
    Answer,
    post_noting_outcome,
    post_with_ref_id,
    reply_record,
    unreadable_reply,
)

# Each outcome is a lowercase clause with no full stop: ``post_noting_outcome`` capitalises it
# and adds one for its note, and ``reply_record`` puts it after a semicolon. A transfer's is
# extended with its ``ref_id`` by ``post_with_ref_id``.
TRANSFER_OUTCOME = "the transfer may have been made: read the bank transfers before trying again"
UNLINK_OUTCOME = (
    "the account may have been unlinked: read the linked bank accounts before trying again"
)

_Record = TypeVar("_Record", BankTransfer, BankAccount)

Direction = Literal["deposit", "withdraw"]

IRA_MESSAGE, UNTYPED_MESSAGE = refusal_messages("account_number")
DEFAULT_IRA_MESSAGE = (
    "the default account is an IRA: transfers into or out of an IRA aren't supported, and a "
    "bank deposit or withdrawal can only use the default account"
)
DEFAULT_UNTYPED_MESSAGE = (
    "Robinhood didn't send the default account's type, so it can't be shown not to be an "
    "IRA; a bank deposit or withdrawal can only use the default account"
)
NOT_DEFAULT_MESSAGE = (
    "account_number names an account other than the default, the only one a bank deposit or "
    "withdrawal can use; move cash between your accounts with transfer_funds_between_accounts"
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


def transfer(  # noqa: PLR0913 -- the transfer's arguments, each a keyword a method passes
    state: ClientState,
    ach_relationship: object,
    amount: object,
    direction: Direction,
    *,
    account_number: object = None,
    ref_id: object = None,
) -> Routine[BankTransfer]:
    """Send one deposit or withdrawal and return the record Robinhood sends back.

    Args:
        state: The client's state.
        ach_relationship: A linked bank account's URL.
        amount: The amount, a ``Decimal``, ``str`` or ``int``.
        direction: ``deposit`` or ``withdraw``.
        account_number: The brokerage account's number, which must name the default
            account, or ``None`` for the default account; the default's number is sent as
            ``account_id`` once the listing shows it isn't an IRA.
        ref_id: The ``ref_id`` to send, or ``None`` to send a fresh UUID4; resolved by
            ``check_ref_id`` before the listing read.

    Returns:
        The transfer.

    Raises:
        TypeError: ``ach_relationship``, ``amount``, ``account_number`` or ``ref_id`` is of a
            type its check refuses; nothing is sent.
        ValueError: The value of ``ach_relationship``, ``amount``, ``account_number`` or
            ``ref_id`` is refused, with nothing sent; or, after the listing read, as
            ``check_transfer_account`` raises it.
        DefaultAccountError: As ``check_transfer_account`` raises it.
        UnreadableFieldError: As ``check_transfer_account`` raises it.
        RequestFailedError: The POST failed; one Robinhood may have acted on carries the
            note ``post_with_ref_id`` adds, naming the ``ref_id`` sent, and that ``ref_id``.
            A failed listing read raises the request path's own, with neither.
        UnexpectedResponseError: A page of the account listing isn't a page of results, or
            links off Robinhood's hosts; or the success reply has no body, isn't a JSON object,
            holds a value a field can't read, has no id, or names an account other than the one
            sent (its ``account_id``, or the account segment of its ``account`` URL as sent,
            ASCII letter case ignored; a null or absent value names none, and any other value
            that isn't an ASCII string counts as another),
            and its detail says the transfer may have been made, naming the ``ref_id`` sent,
            which it also carries.
    """
    relationship = check_relationship_url(ach_relationship)
    value = check_amount(amount)
    number = None if account_number is None else check_account_number(account_number)
    form = {
        "amount": plain_decimal(value),
        "direction": direction,
        "ach_relationship": relationship,
        "ref_id": check_ref_id(ref_id),
    }
    form["account_id"] = yield from check_transfer_account(state, number)
    sent_account = form["account_id"]

    def read(answer: Answer, outcome: str) -> BankTransfer:
        record = _bank_record(BankTransfer, answer, url=TRANSFERS_URL, outcome=outcome)
        if _names_another_bank_account(record.raw, sent_account):
            raise unreadable_reply(
                answer,
                url=TRANSFERS_URL,
                record="a BankTransfer",
                reason=ANOTHER_ACCOUNT_REASON,
                outcome=outcome,
            )
        return record

    return (
        yield from post_with_ref_id(
            state,
            TRANSFERS_URL,
            data=form,
            ref_id=form["ref_id"],
            outcome=TRANSFER_OUTCOME,
            reader=read,
        )
    )


def _names_another_bank_account(raw: Mapping[str, JSONValue], sent: str) -> bool:
    # An ``account`` string that isn't an account URL names no account: a wrong guess at the
    # reply's shape then misses a mismatch rather than refusing a reply that matches. An account
    # URL's segment is compared as sent, so one that isn't the sent number, a percent-encoded
    # form of it included, names another account.
    url = raw.get("account")
    segment = account_url_segment(url) if isinstance(url, str) else url
    return names_another_account(raw.get("account_id"), sent) or names_another_account(
        segment, sent
    )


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
        TypeError: ``bank_id`` isn't a ``str``; nothing is sent.
        ValueError: ``bank_id`` isn't one or more ASCII letters, digits and hyphens; nothing
            is sent.
        RequestFailedError: The POST failed; one Robinhood may have acted on carries the
            note ``post_noting_outcome`` adds.
        UnexpectedResponseError: The success reply isn't a JSON object, holds a value a
            field can't read, or has no id; its detail says the account may have been
            unlinked.
    """
    url = unlink_url(check_bank_id(bank_id))
    answer = yield from post_noting_outcome(state, url, outcome=UNLINK_OUTCOME)
    return record_of_reply(BankAccount, answer, url=url, outcome=UNLINK_OUTCOME)


def record_of_reply(
    model: type[_Record], answer: Answer, *, url: str, outcome: str
) -> _Record | None:
    """Read the success reply to an unlink's POST as a record with an id.

    A reply with a body is read with ``reply_record``, whose docstring gives the rule.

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
    return _bank_record(model, answer, url=url, outcome=outcome)


def _bank_record(model: type[_Record], answer: Answer, *, url: str, outcome: str) -> _Record:
    """Read a POST's success reply as a ``model`` with an id; one with no body raises."""
    return reply_record(
        answer,
        lambda value: build(model, value),
        lambda record: record.id,
        url=url,
        record=f"a {model.__name__}",
        outcome=outcome,
    )
