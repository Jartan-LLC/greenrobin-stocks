"""What the banking sub-packages share: bank records, input checks, URLs and the paged read.

``BankAccount`` and ``BankTransfer`` are exported. ``check_bank_id``,
``check_relationship_url``, ``read_records`` and the URLs are package-private: the
sub-packages import them from here. Each check raises before anything is sent, with a fixed
message that never holds the value.
"""

import re
from datetime import datetime
from decimal import Decimal
from typing import TypeVar

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._request import paginate

__all__ = ["BankAccount", "BankTransfer"]

BANK_ID_RULE = r"[A-Za-z0-9-]+"
RELATIONSHIPS_URL = "https://api.robinhood.com/ach/relationships/"
TRANSFERS_URL = "https://api.robinhood.com/ach/transfers/"
# The rule's classes are explicit ASCII ranges, and a full match refuses a trailing newline.
_RELATIONSHIP_URL_RULE = re.escape(RELATIONSHIPS_URL) + BANK_ID_RULE + "/"


class BankTransfer(Model):
    """One deposit or withdrawal between a linked bank account and the brokerage account.

    Attributes:
        id: The transfer's id, as Robinhood sends it.
        state: The transfer's state, such as ``pending``, as text.
        amount: The amount, an exact ``Decimal``.
        direction: ``deposit`` or ``withdraw``, as text.
        ach_relationship: The URL of the linked bank account the money moves through.
        ref_id: The reference id the request carried.

    Every other field Robinhood sends is in ``raw``.
    """

    id: str | None = text_field()
    state: str | None = text_field()
    amount: Decimal | None = number_field()
    direction: str | None = text_field()
    ach_relationship: str | None = text_field()
    ref_id: str | None = text_field()


class BankAccount(Model):
    """One bank account linked to the login, as Robinhood calls it an ACH relationship.

    Attributes:
        id: The relationship's id, a UUID.
        url: The relationship's URL, which a deposit or withdrawal takes as
            ``ach_relationship``.
        account: The URL of the brokerage account the bank account is linked to.
        state: The relationship's state, as text.
        unlinked_at: When it was unlinked, a timezone-aware ``datetime``.
        unlink: The URL that unlinks it, as text.
        verification_method: How the bank account was verified, as text.
        bank_account_nickname: The bank account's nickname, as text.
        bank_account_number: The bank account's number as Robinhood sends it, as text, so
            a leading zero is kept.
        bank_account_type: The bank account's type, as text.
        bank_account_holder_name: The name of the bank account's holder, as text.
        bank_routing_number: The bank's routing number, as text, so a leading zero is
            kept.
        source_type: Where the link came from, as text.
        verified: Whether the bank account is verified, true or false.
        has_outgoing_wire_details: Whether it holds details for outgoing wires, true or
            false.
        initial_deposit: The deposit made when it was linked, a decimal number (an exact
            ``Decimal``).
        created_at: When it was linked, a timezone-aware ``datetime``.
        first_created_at: When it was first linked, a timezone-aware ``datetime``.

    Every other field Robinhood sends is in ``raw``.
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
        raise ValueError(
            "bank_id must be a linked bank account's id: ASCII letters, digits and hyphens"
        )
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
        raise ValueError(
            "ach_relationship must be the url of a linked bank account (BankAccount.url): "
            "https://api.robinhood.com/ach/relationships/ then the account's id, then a slash"
        )
    return value


M = TypeVar("M", bound=Model)


def read_records(state: ClientState, url: str, model: type[M]) -> Routine[list[M]]:
    """Read every page from ``url`` and build one ``model`` per record, in page order.

    No query string is sent: the first GET is ``url`` as given, and each later page is its
    ``next`` link. Records are built only after the last page, so a failed page raises the
    request path's exception and an unreadable record raises ``UnreadableFieldError``;
    neither returns a list.
    """
    items = yield from paginate(state, url)
    return [build(model, item) for item in items]
