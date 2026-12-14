"""The routine of a transfer between the login's accounts: the checks, three reads, then two POSTs.

Every check of an argument runs before the first request, so a refused argument sends
nothing. The listing is read once for both accounts, and every check it serves runs before
anything else is sent. Then the transfer accounts are read, for each side's ``account_id``,
and the transfer is validated; pre-create and create follow with the same body, and create's
reply naming another account than a side sent raises. The routine logs and remembers nothing.
"""

from collections.abc import Sequence
from uuid import uuid4

from greenrobin_stocks._accounts import (
    check_account_number,
    entry_number,
    list_account_entries,
    listed_entries,
)
from greenrobin_stocks._banking._bank_records import check_amount, refuse_ira
from greenrobin_stocks._banking._internal_transfers.models import InternalTransfer
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError, paginate, request
from greenrobin_stocks._request.entries import (
    Answer,
    post_noting_outcome,
    reply_record,
    unreadable_reply,
)

TRANSFER_ACCOUNTS_URL = "https://bonfire.robinhood.com/transfer/accounts/"
VALIDATION_URL = "https://api.robinhood.com/bff-mm/transfer/validation"
PRE_CREATE_URL = "https://bonfire.robinhood.com/transfer/pre_create/"
CREATE_URL = "https://bonfire.robinhood.com/transfer/create/"

FROM = "from_account_number"
TO = "to_account_number"

# A lowercase clause with no full stop: ``post_noting_outcome`` capitalises it and adds one
# for its note, and a create reply without a transfer id puts it after a semicolon.
OUTCOME = "the transfer may have been made: read get_unified_transfers() before trying again"
NOT_SENT = "the transfer's create request wasn't sent"

SAME_MESSAGE = "from_account_number and to_account_number name the same account"
OFFERED_DETAIL = (
    "an entry of the transfer accounts can't be read; only reads were sent, so no money has moved"
)
VALIDATION_DETAIL = (
    "Robinhood's transfer validation didn't accept the transfer, or its answer can't be used; "
    f"{NOT_SENT}"
)
ACTION_DETAIL = f"Robinhood asks for an action the library can't take; {NOT_SENT}"
PRE_CREATE_DETAIL = f"the pre-create answer can't be used; {NOT_SENT}"
# The reason create's reply naming another account gives; it names no account.
ANOTHER_ACCOUNT_REASON = "it names an account other than the one asked for"

# The only listing type and transfer-account type a transfer has been seen to complete with.
INDIVIDUAL = "individual"
BROKERAGE = "rhs"


def transfer_between_accounts(
    state: ClientState, amount: object, from_account_number: object, to_account_number: object
) -> Routine[InternalTransfer]:
    """Move ``amount`` of cash from one listed individual account to another.

    Args:
        state: The client's state.
        amount: The amount, a ``Decimal``, ``str`` or ``int``.
        from_account_number: The account the cash leaves.
        to_account_number: The account the cash reaches.

    Returns:
        Create's reply, with a transfer id.

    Raises:
        TypeError: An argument of a type the checks refuse; nothing is sent.
        ValueError: A refused amount or number, or both naming one account; nothing is sent.
            An account unlisted, case-ambiguous, the same listed account as the other, or not
            individual; only the listing was read. An account the transfer accounts don't
            offer as a brokerage account; only reads were sent.
        UnreadableFieldError: A listed entry can't be read; only the listing was read.
        UnexpectedResponseError: A transfer account can't be read, the validation isn't
            ``isSuccess`` true, pre-create's answer asks for an action or can't be used, or
            create's reply has no usable transfer id, or its ``source`` or ``sink`` names an
            account other than the one sent (an ``id`` compared with letter case ignored; a
            side that isn't an object, or an ``id`` that isn't a string, counts as another).
        RequestFailedError: A request failed. Which failures carry the note that the transfer
            may have been made is in ``transfer_funds_between_accounts``' docstring.
    """
    value = check_amount(amount)
    source_number = check_account_number(from_account_number, name=FROM)
    sink_number = check_account_number(to_account_number, name=TO)
    if source_number == sink_number:
        raise ValueError(SAME_MESSAGE)
    entries = yield from list_account_entries(state)
    source_entries = listed_entries(entries, source_number, name=FROM)
    sink_entries = listed_entries(entries, sink_number, name=TO)
    source_listed, sink_listed = entry_number(source_entries[0]), entry_number(sink_entries[0])
    if source_listed == sink_listed:
        raise ValueError(SAME_MESSAGE)
    check_individual(source_entries, FROM)
    check_individual(sink_entries, TO)
    offered = yield from paginate(state, TRANSFER_ACCOUNTS_URL)
    accounts = offered_accounts(offered)
    source_id = offered_id(accounts, source_listed, FROM)
    sink_id = offered_id(accounts, sink_listed, TO)
    # Two places as written, the form the recorded transfer sent; the amount check has
    # already refused more, so nothing is rounded.
    amount_text = format(value, ".2f")
    yield from validate(state, amount_text, source_id, sink_id)
    body: JSONValue = {
        "id": str(uuid4()),
        "additional_data": {"entry_point": 5},
        "amount": amount_text,
        "currency": "usd",
        "frequency": "once",
        "source": {"id": source_id, "type": BROKERAGE},
        "sink": {"id": sink_id, "type": BROKERAGE},
    }
    answer = yield from post_noting_outcome(state, PRE_CREATE_URL, json=body, outcome=OUTCOME)
    check_pre_create(answer)
    answer = yield from post_noting_outcome(state, CREATE_URL, json=body, outcome=OUTCOME)
    record = transfer_of(answer)
    for key, sent in (("source", source_id), ("sink", sink_id)):
        named: JSONValue = record.raw.get(key)
        if named is None:
            continue
        if not isinstance(named, dict) or _names_another(named.get("id"), sent):
            raise unreadable_reply(
                answer,
                url=CREATE_URL,
                record="an InternalTransfer",
                reason=ANOTHER_ACCOUNT_REASON,
                outcome=OUTCOME,
            )
    return record


def _names_another(account_id: JSONValue | None, sent: str) -> bool:
    # The bank transfers' ``names_another_account`` rule; this sub-package imports no sibling.
    if account_id is None:
        return False
    return not isinstance(account_id, str) or account_id.casefold() != sent.casefold()


def check_individual(entries: tuple[JSONValue, ...], name: str) -> None:
    """Refuse ``name``'s account unless every listed entry holding it is an individual account.

    Raises:
        ValueError: An entry is an IRA, of no type, or of another type, checked in that order.
        UnreadableFieldError: An entry holds a value ``Account`` can't read.
    """
    untyped_message = (
        f"{name} names an account whose type Robinhood didn't send, so it can't be shown "
        "not to be an IRA"
    )
    accounts = refuse_ira(entries, ira_message=_ira_message(name), untyped_message=untyped_message)
    if any(a.brokerage_account_type != INDIVIDUAL for a in accounts):
        raise ValueError(
            f"{name} isn't an individual brokerage account: this method transfers only between "
            "individual accounts"
        )


def _ira_message(name: str) -> str:
    return (
        f"{name} names a retirement account (IRA): transfers into or out of an IRA aren't supported"
    )


def offered_accounts(offered: list[JSONValue]) -> list[tuple[str, dict[str, JSONValue]]]:
    """Pair each transfer account with its ``account_number``, in the page's order.

    Raises:
        UnexpectedResponseError: An entry isn't an object, or its number isn't a string.
    """
    accounts: list[tuple[str, dict[str, JSONValue]]] = []
    for entry in offered:
        if not isinstance(entry, dict) or not isinstance(
            number := entry.get("account_number"), str
        ):
            raise _unreadable_offered(offered)
        accounts.append((number, entry))
    return accounts


def offered_id(accounts: list[tuple[str, dict[str, JSONValue]]], listed: str, name: str) -> str:
    """Return the ``account_id`` of the one brokerage transfer account holding ``listed``.

    Only the entries holding ``listed`` are read past their number, so an unrelated entry
    whose other values are odd never stops a transfer.

    Raises:
        ValueError: An entry holding ``listed`` is typed as an IRA; or no entry, several, or
            one of another type holds it.
        UnexpectedResponseError: An entry holding ``listed`` has a ``type`` or ``account_id``
            that isn't a string, or an empty ``account_id``.
    """
    matched = [entry for number, entry in accounts if number == listed]
    kinds = [kind for entry in matched if isinstance(kind := entry.get("type"), str)]
    if len(kinds) != len(matched):
        raise _unreadable_offered([entry for _, entry in accounts])
    # Any ``ira_`` type gets the IRA message, kinds ``Account.is_ira`` doesn't know included;
    # every type but ``rhs`` is refused below whatever its message.
    if any(kind.startswith("ira_") for kind in kinds):
        raise ValueError(_ira_message(name))
    if kinds != [BROKERAGE]:
        raise ValueError(f"{name} names an account not offered for transfers between accounts")
    account_id = matched[0].get("account_id")
    if not isinstance(account_id, str) or not account_id:
        raise _unreadable_offered([entry for _, entry in accounts])
    return account_id


def _unreadable_offered(entries: Sequence[JSONValue]) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        method="GET", url=TRANSFER_ACCOUNTS_URL, status=None, body=entries, detail=OFFERED_DETAIL
    )


def validate(state: ClientState, amount_text: str, source_id: str, sink_id: str) -> Routine[None]:
    """Send the transfer's validation, and refuse any answer but ``isSuccess`` true.

    Raises:
        UnexpectedResponseError: The answer isn't an object whose ``isSuccess`` is ``true``;
            ``status`` is ``None`` and ``body`` the answer.
    """
    query = {
        "direction": "TRANSFER_DIRECTION_INTERNAL",
        "state": "TRANSFER_STATE_EDIT",
        "amount.amount": amount_text,
        "amount.currency": "USD",
        "source.id": source_id,
        "sink.id": sink_id,
    }
    answer = yield from request(state, "GET", VALIDATION_URL, params=query)
    if not (isinstance(answer, dict) and answer.get("isSuccess") is True):
        raise UnexpectedResponseError(
            method="GET", url=VALIDATION_URL, status=None, body=answer, detail=VALIDATION_DETAIL
        )


def check_pre_create(answer: Answer) -> None:
    """Let create go out only after a pre-create answer with an empty action list.

    Raises:
        UnexpectedResponseError: The answer lists an action, or isn't an object with a
            ``pre_transfer_actions`` list; ``status`` and ``body`` are the answer's.
    """
    reply = answer.value
    actions = reply.get("pre_transfer_actions") if isinstance(reply, dict) else None
    if isinstance(actions, list) and not actions:
        return
    detail = ACTION_DETAIL if isinstance(actions, list) else PRE_CREATE_DETAIL
    raise UnexpectedResponseError(
        method="POST", url=PRE_CREATE_URL, status=answer.status, body=reply, detail=detail
    )


def transfer_of(answer: Answer) -> InternalTransfer:
    """Read create's reply as an ``InternalTransfer`` with a transfer id.

    Robinhood may have acted on create, so it reads the reply with ``reply_record``, whose
    docstring gives the rule; the record's id is its ``transfer_id``.

    Raises:
        UnexpectedResponseError: The reply has no body, isn't a JSON object, holds a
            ``transfer_id`` that isn't a string, or has none or an empty one; ``status`` and
            ``body`` are the reply's, and the message says the transfer may have been made.
    """
    return reply_record(
        answer,
        lambda value: build(InternalTransfer, value),
        lambda record: record.transfer_id,
        url=CREATE_URL,
        record="an InternalTransfer",
        outcome=OUTCOME,
    )
