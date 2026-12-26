"""What the banking sub-packages share: bank records, input checks and URLs.

``BankAccount`` and ``BankTransfer`` are exported. ``check_bank_id``,
``check_relationship_url``, ``check_amount``, ``refuse_ira``, ``refusal_messages``,
``names_another_account``, ``ANOTHER_ACCOUNT_REASON`` and the URLs are package-private: the
sub-packages import them from here. Each argument check raises before anything is sent.
``check_bank_id`` and ``check_relationship_url`` never show a refused value, and their messages
say so: a bank account number typed with a space or a mask fails the id rule, and a URL may carry
a query or userinfo; their ``TypeError`` names only the type. ``check_amount``'s type and value
refusals come from ``check_number`` and follow the numeric-input rule; its own two, for an amount
not greater than zero or with more than two places, show the refused amount in plain form.
``refuse_ira`` is no argument check: it runs on listing entries already read, with the caller's
messages, and ``refusal_messages`` words the IRA and untyped refusals every transfer gives for an
argument. ``names_another_account`` is the one rule every transfer applies to the account its
reply names.
"""

import re
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from greenrobin_stocks._accounts import Account
from greenrobin_stocks._inputs.numeric_input import check_number, plain_decimal
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._request import JSONValue

__all__ = ["BankAccount", "BankTransfer"]

BANK_ID_RULE = r"[A-Za-z0-9-]+"
RELATIONSHIPS_URL = "https://api.robinhood.com/ach/relationships/"
TRANSFERS_URL = "https://api.robinhood.com/ach/transfers/"
# The rule's classes are explicit ASCII ranges, and a full match refuses a trailing newline.
_RELATIONSHIP_URL_RULE = re.escape(RELATIONSHIPS_URL) + BANK_ID_RULE + "/"

# The places a transfer amount may have as written: whole cents.
MAX_PLACES = 2
# The reason a transfer's reply naming another account gives; it names no account.
ANOTHER_ACCOUNT_REASON = "it names an account other than the one asked for"


class BankTransfer(Model):
    """One deposit or withdrawal between a linked bank account and the brokerage account.

    Attributes:
        id: The transfer's id.
        state: The transfer's state.
        amount: The amount.
        direction: The transfer's direction.
        ach_relationship: The URL of the linked bank account the money moves through.
        ref_id: The reference id the request carried.
        created_at: When the transfer was created.

    Every other field Robinhood sends is in ``raw``.
    """

    id: str | None = text_field()
    state: str | None = text_field()
    amount: Decimal | None = number_field()
    direction: str | None = text_field()
    ach_relationship: str | None = text_field()
    ref_id: str | None = text_field()
    created_at: datetime | None = timestamp_field()


class BankAccount(Model):
    """One bank account linked to the login, which Robinhood calls an ACH relationship.

    Attributes:
        id: The relationship's id, a UUID.
        url: The relationship's URL, which a deposit or withdrawal takes as
            ``ach_relationship``.
        account: The URL of the brokerage account the bank account is linked to.
        state: The relationship's state.
        unlinked_at: When it was unlinked, timezone-aware.
        unlink: The URL that unlinks it.
        verification_method: How the bank account was verified.
        bank_account_nickname: The bank account's nickname.
        bank_account_number: The bank account's number as Robinhood sends it, kept as
            text so a leading zero survives.
        bank_account_type: The bank account's type.
        bank_account_holder_name: The name of the bank account's holder.
        bank_routing_number: The bank's routing number, kept as text so a leading zero
            survives.
        source_type: Where the link came from.
        verified: Whether the bank account is verified.
        has_outgoing_wire_details: Whether it holds details for outgoing wires.
        initial_deposit: The deposit made when it was linked.
        created_at: When it was linked, timezone-aware.
        first_created_at: When it was first linked, timezone-aware.

    Every other field Robinhood sends is in ``raw``. These fields came back ``null`` in every
    live read, so they stay in ``.raw``: ``document_request``, ``verification_workflow_id``,
    ``verify_micro_deposits``, ``wire_routing_number`` and ``withdrawal_limit``. The
    Limitations page's "Response fields" section says which accounts were read.
    """

    id: str | None = id_field()
    url: str | None = text_field()
    account: str | None = text_field()
    state: str | None = text_field()
    unlinked_at: datetime | None = timestamp_field()
    unlink: str | None = text_field()
    verification_method: str | None = text_field()
    bank_account_nickname: str | None = text_field()
    bank_account_number: str | None = text_field()
    bank_account_type: str | None = text_field()
    bank_account_holder_name: str | None = text_field()
    bank_routing_number: str | None = text_field()
    source_type: str | None = text_field()
    verified: bool | None = boolean_field()
    has_outgoing_wire_details: bool | None = boolean_field()
    initial_deposit: Decimal | None = number_field()
    created_at: datetime | None = timestamp_field()
    first_created_at: datetime | None = timestamp_field()


def check_bank_id(value: object) -> str:
    """Return a linked bank account's id unchanged, or raise before anything is sent.

    Args:
        value: The caller's ``bank_id``.

    Returns:
        ``value``, unchanged.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` isn't one or more ASCII letters, digits and hyphens.
    """
    if not isinstance(value, str):
        raise TypeError(f"bank_id must be a str, not {type(value).__name__}")
    if re.fullmatch(BANK_ID_RULE, value) is None:
        msg = (
            "bank_id must be a linked bank account's id, one or more ASCII letters, digits or '-'; "
            "the value isn't shown"
        )
        raise ValueError(msg)
    return value


def check_relationship_url(value: object) -> str:
    """Return a linked bank account's URL unchanged, or raise before anything is sent.

    The whole string must be ``https://api.robinhood.com/ach/relationships/``, an id
    ``check_bank_id`` accepts, then ``/``, compared exactly, so no value is normalised into
    an accepted one.

    Args:
        value: The caller's ``ach_relationship``.

    Returns:
        ``value``, unchanged.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` isn't a linked bank account's URL.
    """
    if not isinstance(value, str):
        raise TypeError(
            "ach_relationship must be a str, the url of a linked bank account, "
            f"not {type(value).__name__}"
        )
    if re.fullmatch(_RELATIONSHIP_URL_RULE, value) is None:
        msg = (
            "ach_relationship must be a linked bank account's url (BankAccount.url), "
            "https://api.robinhood.com/ach/relationships/<id>/; the value isn't shown"
        )
        raise ValueError(msg)
    return value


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
        msg = f"amount must be greater than zero, not {plain_decimal(value)}"
        raise ValueError(msg)
    # Finite by the rule, so the exponent is an int.
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -MAX_PLACES:
        msg = (
            f"amount is {plain_decimal(value)}, but a transfer amount takes at most {MAX_PLACES} "
            "decimal places as written; the library doesn't round it"
        )
        raise ValueError(msg)
    return value


def refuse_ira(
    entries: Sequence[JSONValue], *, ira_message: str, untyped_message: str
) -> list[Account]:
    """Return the accounts of the listed entries holding one account, unless one is an IRA.

    An account whose type Robinhood didn't send can't be shown not to be an IRA, so it is
    refused too. Every entry is built before either check.

    Args:
        entries: The listing entries holding the account.
        ira_message: The message when an entry is an IRA.
        untyped_message: The message when none is an IRA but one has no type.

    Returns:
        One ``Account`` per entry, in order.

    Raises:
        ValueError: An entry is an IRA, or, when none is, an entry has no type.
        UnreadableFieldError: An entry holds a value ``Account`` can't read.
    """
    accounts = [build(Account, entry) for entry in entries]
    if any(a.is_ira for a in accounts):
        raise ValueError(ira_message)
    if any(a.is_ira is None for a in accounts):
        raise ValueError(untyped_message)
    return accounts


def refusal_messages(name: str) -> tuple[str, str]:
    """The IRA and untyped refusals of the account the argument ``name`` names.

    Every transfer takes both texts from here, so the money paths word them alike.

    Args:
        name: The argument naming the account, as the caller wrote it.

    Returns:
        The message when the account is an IRA, then the one when its type wasn't sent.
    """
    return (
        f"{name} names a retirement account (IRA): transfers into or out of an IRA aren't supported",
        f"{name} names an account whose type Robinhood didn't send, so it can't be shown not to "
        "be an IRA",
    )


def names_another_account(value: JSONValue | None, sent: str) -> bool:
    """Whether a reply's account value names an account other than ``sent``.

    ``None`` names none. An ASCII string names the account it holds, ASCII letter case
    ignored, as a listed number is matched. Any other value, a string that isn't ASCII
    included, can't be shown to name ``sent``, so it counts as another; and so does every value
    when ``sent`` isn't ASCII.

    >>> names_another_account("5rx00001", "5RX00001"), names_another_account(None, "1")
    (False, False)
    >>> names_another_account("2", "1"), names_another_account(1, "1")
    (True, True)
    >>> names_another_account("5RXß", "5RXSS")
    True
    """
    if value is None:
        return False
    if isinstance(value, str) and value.isascii() and sent.isascii():
        return value.lower() != sent.lower()
    return True
