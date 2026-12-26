"""The bank reads' URLs, the ``direction`` check and their routines.

Each routine checks its input on its first step, before its first request, so a refused
call sends nothing on either client. A caller's bank id enters a URL only after
``check_bank_id``; a ``direction`` never enters one, it only picks one of two constants.
"""

from typing import Final, cast

from greenrobin_stocks._banking._bank_reads.models import UnifiedTransfer
from greenrobin_stocks._banking._bank_records import (
    RELATIONSHIPS_URL,
    TRANSFERS_URL,
    BankAccount,
    BankTransfer,
    check_bank_id,
)
from greenrobin_stocks._banking._paged_read import read_records
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._orders.choices import match_choice
from greenrobin_stocks._request import request

RECEIVED_TRANSFERS_URL: Final[str] = "https://api.robinhood.com/ach/received/transfers/"
UNIFIED_TRANSFERS_URL: Final[str] = "https://bonfire.robinhood.com/paymenthub/unified_transfers/"


def transfers_url(direction: object) -> str:
    """Return the URL of the bank-transfer list ``direction`` names, or raise.

    Args:
        direction: ``None`` for the transfers made from Robinhood, ``"received"`` for the
            transfers Robinhood received.

    Returns:
        One of the two bank-transfer URLs.

    Raises:
        TypeError: ``direction`` is neither ``None`` nor a ``str``; the message names its
            type, never the value.
        ValueError: ``direction`` is a ``str`` other than ``"received"``; the message shows
            the value.
    """
    if direction is None:
        return TRANSFERS_URL
    if match_choice(direction, "direction", ("received",)) is None:
        # str's own __repr__, so a str subclass can't change the message or raise.
        shown = str.__repr__(cast("str", direction))
        msg = f"direction must be None or 'received', not {shown}"
        raise ValueError(msg)
    return RECEIVED_TRANSFERS_URL


def read_linked_bank_accounts(state: ClientState) -> Routine[list[BankAccount]]:
    """Read every linked bank account, unlinked ones included."""
    return (yield from read_records(state, RELATIONSHIPS_URL, BankAccount))


def read_bank_account(state: ClientState, bank_id: object) -> Routine[BankAccount]:
    """Check ``bank_id``, then read that one bank account."""
    checked = check_bank_id(bank_id)
    reply = yield from request(state, "GET", f"{RELATIONSHIPS_URL}{checked}/")
    return build(BankAccount, reply)


def read_bank_transfers(state: ClientState, direction: object) -> Routine[list[BankTransfer]]:
    """Check ``direction``, then read every bank transfer of the list it names."""
    url = transfers_url(direction)
    return (yield from read_records(state, url, BankTransfer))


def read_unified_transfers(state: ClientState) -> Routine[list[UnifiedTransfer]]:
    """Read every unified transfer."""
    return (yield from read_records(state, UNIFIED_TRANSFERS_URL, UnifiedTransfer))
