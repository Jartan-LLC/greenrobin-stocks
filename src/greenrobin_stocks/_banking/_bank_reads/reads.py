"""The bank reads' URLs, the ``direction`` check and their routines.

Each routine checks its input on its first step, before its first request, so a refused
call sends nothing on either client. A caller's bank id enters a URL only after
``check_bank_id``; a ``direction`` never enters one, it only picks one of two constants.
"""

from typing import Final, TypeVar

from greenrobin_stocks._banking._bank_reads.models import UnifiedTransfer
from greenrobin_stocks._banking._bank_records import (
    RELATIONSHIPS_URL,
    BankAccount,
    BankTransfer,
    check_bank_id,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import Model, build
from greenrobin_stocks._request import paginate, request

BANK_TRANSFERS_URL: Final[str] = "https://api.robinhood.com/ach/transfers/"
RECEIVED_TRANSFERS_URL: Final[str] = "https://api.robinhood.com/ach/received/transfers/"
UNIFIED_TRANSFERS_URL: Final[str] = "https://bonfire.robinhood.com/paymenthub/unified_transfers/"
DIRECTION_MESSAGE: Final[str] = 'direction must be None or "received"'

M = TypeVar("M", bound=Model)


def transfers_url(direction: object) -> str:
    """Return the URL of the bank-transfer list ``direction`` names, or raise.

    A comparison, not a lookup table: a table would hash the value first, so an unhashable
    ``direction`` would raise ``TypeError`` instead of the fixed ``ValueError``.

    Args:
        direction: ``None`` for the transfers made from Robinhood, ``"received"`` for the
            transfers Robinhood received.

    Returns:
        One of the two bank-transfer URLs.

    Raises:
        ValueError: ``direction`` is anything else; the message never holds the value.
    """
    if direction is None:
        return BANK_TRANSFERS_URL
    if isinstance(direction, str) and direction == "received":
        return RECEIVED_TRANSFERS_URL
    raise ValueError(DIRECTION_MESSAGE)


def read_records(state: ClientState, url: str, model: type[M]) -> Routine[list[M]]:
    """Read every page from ``url`` and build one ``model`` per record, in page order.

    No query string is sent: the first GET is ``url`` as given, and each later page is its
    ``next`` link. Records are built only after the last page, so a failed page raises the
    request path's exception and an unreadable record raises ``UnreadableFieldError``;
    neither returns a list.
    """
    items = yield from paginate(state, url)
    return [build(model, item) for item in items]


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
