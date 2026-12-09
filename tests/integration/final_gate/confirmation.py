"""The final-gate tool's confirmation screen: what the run will act on, approved once.

The run shows it after the account reads and the picks, before any order or transfer. It
names the gate account, its options level and its number masked as every screen masks it, the
recent day-trade count, how the changes were found and each section the run runs with why it was
chosen, each role's instrument with why the run trades it, and, when the transfers section
runs, the account the $1 internal transfer goes to, by its listing label, and any $1 bank or
internal transfer made in the run's day (``transfer_day.day_window``), so a re-run shows the
transfers an earlier run sent. The owner types the approval word once to go on; any other
answer stops the run with nothing sent.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from greenrobin_stocks import BankTransfer, UnifiedTransfer
from tests.integration.final_gate.output import ACCOUNT_MASK, GateAccount, mask_account
from tests.integration.final_gate.picks import Pick
from tests.integration.final_gate.selection import Selection, in_order
from tests.integration.final_gate.steps import GateSection
from tests.integration.final_gate.transfer_day import DayWindow, in_window, internal_in

CONFIRMATION_OPEN: Final = "----- confirmation screen -----"
CONFIRMATION_CLOSE: Final = "----- end of confirmation screen -----"
CONFIRMATION_PROMPT: Final = "type approve to go on; anything else stops the run with nothing sent"
CONFIRMATION_DECLINED: Final = "declined; nothing was sent"
NAMED_ACCOUNT: Final = "named by --account"
DEFAULT_ACCOUNT: Final = "the listing's default"
NO_OPTIONS_LEVEL: Final = "no options level"
"""What the account line shows for a gate account whose record gives no options level."""
TRANSFERS_PREFIX: Final = "today's $1 transfers: "
INTERNAL_TO_PREFIX: Final = "$1 internal transfer to: "
BANK_DEFAULT_PREFIX: Final = "$1 bank transfers also in: "

_DOLLAR: Final = Decimal(1)
_UNKNOWN: Final = "unknown"
_UNLISTED: Final = "unlisted"


@dataclass(frozen=True, kw_only=True)
class Confirmation:
    """What the confirmation screen shows.

    Its fields are keyword-only: ``transfers`` and ``internal_to`` share a type, so swapped
    positional values would type-check and put a line under the wrong heading.

    Attributes:
        account: The gate account, whose type the screen shows and whose number, and the
            listing's other numbers, it masks.
        option_level: The gate account's ``effective_option_level``, or ``None``.
        account_named: Whether ``--account`` named the gate account.
        day_trades: The recent day-trade count.
        selection: The sections the run runs, and why.
        picks: Each role's instrument, in the order the screen lists them.
        transfers: The transfers line's text after its prefix, or ``None`` for no line.
        internal_to: The internal transfer line's text after its prefix, or ``None`` for no
            line.
        bank_default: The line's text, after its prefix, naming the default account the $1
            bank transfers also move money in, or ``None`` for no line.
    """

    account: GateAccount
    option_level: str | None
    account_named: bool
    day_trades: int
    selection: Selection
    picks: Sequence[Pick]
    transfers: str | None
    internal_to: str | None = None
    bank_default: str | None = None


def confirmation_screen(confirmation: Confirmation) -> list[str]:
    """Word the confirmation screen.

    Args:
        confirmation: What it shows.

    Returns:
        The screen's lines, opening and closing with its fixed lines, every occurrence of
        the gate account's number and of the listing's other numbers masked.
    """
    how = NAMED_ACCOUNT if confirmation.account_named else DEFAULT_ACCOUNT
    selection = confirmation.selection
    lines = [
        f"gate account: {confirmation.account.type}, "
        f"{confirmation.option_level or NO_OPTIONS_LEVEL}, {ACCOUNT_MASK}, {how}",
        f"day trades: {confirmation.day_trades}",
        f"changes since: {selection.base}",
        *(f"section {section.value}: {why}" for section, why in selection.chosen.items()),
        f"section {GateSection.READS.value}: always",
        *(f"{pick.role}: {pick.shown} ({pick.why})" for pick in confirmation.picks),
    ]
    if selection.left_out:
        left_out = ", ".join(section.value for section in in_order(selection.left_out))
        lines.append(f"left out by --only: {left_out}")
    if confirmation.internal_to is not None:
        lines.append(INTERNAL_TO_PREFIX + confirmation.internal_to)
    if confirmation.bank_default is not None:
        lines.append(BANK_DEFAULT_PREFIX + confirmation.bank_default)
    if confirmation.transfers is not None:
        lines.append(TRANSFERS_PREFIX + confirmation.transfers)
    masked = [mask_account(line, confirmation.account) for line in lines]
    return [CONFIRMATION_OPEN, *masked, CONFIRMATION_PROMPT, CONFIRMATION_CLOSE]


def todays_transfers(
    bank: Iterable[BankTransfer],
    internal: Iterable[UnifiedTransfer],
    labels: Mapping[str, str],
    window: DayWindow,
) -> str | None:
    """Word the $1 transfers made in the run's day, for the confirmation screen.

    Args:
        bank: The login's bank transfers.
        internal: The login's transfer history records.
        labels: Each listed account number's ``A<n>`` label.
        window: The run's day, from ``transfer_day.day_window``.

    Returns:
        ``<direction> <state>`` for each $1 bank transfer in the day, then ``internal <state>,
        <from> to <to>`` for each $1 internal transfer, the accounts by their labels
        (``unlisted`` for an account the listing doesn't hold), joined by commas; ``None``
        when there is none. A record whose creation time is absent or unreadable counts.
    """
    found = [
        f"{transfer.direction or _UNKNOWN} {transfer.state or _UNKNOWN}"
        for transfer in bank
        if transfer.amount == _DOLLAR and in_window(transfer.raw.get("created_at"), window)
    ]
    found += [
        f"internal {record.state or _UNKNOWN}, "
        f"{labels.get(record.originating_account_id or '', _UNLISTED)} to "
        f"{labels.get(record.receiving_account_id or '', _UNLISTED)}"
        for record in internal_in(internal, window)
        if record.amount == _DOLLAR
    ]
    return ", ".join(found) if found else None
