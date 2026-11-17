"""The bank records the banking sub-packages share: two models and two input checks.

``BankAccount`` and ``BankTransfer`` are exported. ``check_bank_id`` and
``check_relationship_url`` are package-private: the sub-packages import them from here.
Each check raises before anything is sent, with a fixed message that never holds the value.
"""

import re
from datetime import datetime
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)

__all__ = ["BankAccount", "BankTransfer"]

BANK_ID_RULE = r"[A-Za-z0-9-]+"
RELATIONSHIPS_URL = "https://api.robinhood.com/ach/relationships/"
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

    Every other field Robinhood sends is in ``raw``. CAP-008's bank-account reads add
    fields to it.
    """

    id: str | None = id_field()
    url: str | None = text_field()
    account: str | None = text_field()
    state: str | None = text_field()
    unlinked_at: datetime | None = timestamp_field()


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
