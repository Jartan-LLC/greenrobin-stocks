"""The final-gate tool's confirmation screen: what the run will act on, approved once.

The run shows it after the account reads and the picks, before any order or transfer. It
names the gate account, its options level and its number masked as every screen masks it, the
recent day-trade count, how the changes were found and each section the run runs with why it was
chosen, each role's instrument with why the run trades it, and, when the transfers section
runs, the account the $1 internal transfer goes to, by its listing label, and any $1 bank or
internal transfer made in the run's day (``transfer_day.day_window``), so a re-run shows the
transfers an earlier run sent. When the stock orders run it shows the round-trip budget, the
stock round trips the day-trade count allows; then, under a note that they were read now, each
chosen order step's planned price and cash need, in table order. A step's plan (:data:`Plan`)
comes from the pricing half its own runner calls (:func:`plan_of`): it is display only, since
the step reads and prices again before its own screen, and a read that fails is the step's line,
not a stop. The owner types the approval word once to go on; any other answer stops the run
with nothing sent.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, TypeAlias

from greenrobin_stocks import BankTransfer, UnifiedTransfer
from tests.integration.final_gate.orders import Skip
from tests.integration.final_gate.output import ACCOUNT_MASK, GateAccount, mask_account
from tests.integration.final_gate.picks import Pick
from tests.integration.final_gate.selection import Selection, in_order
from tests.integration.final_gate.steps import GateSection, Step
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
BANK_DEFAULT_PREFIX: Final = "$1 bank transfers in: "
ROUND_TRIP_BUDGET_PREFIX: Final = "round-trip budget: "
PLANNED_NOTE: Final = (
    "the planned figures below are read now: each step reads and prices again before its own screen"
)
PLANNED_PREFIX: Final = "planned "
NO_FIGURE: Final = "none"
"""What a planned line shows for a price the order carries none of, or a cash need it hasn't."""

_DOLLAR: Final = Decimal(1)
_UNKNOWN: Final = "unknown"
_UNLISTED: Final = "unlisted"

Figures: TypeAlias = tuple[Decimal | None, Decimal | None]
"""A step's planned price and cash need, each ``None`` when the order has none."""


@dataclass(frozen=True)
class Planned:
    """An order step's figures, worked out before the confirmation by its own pricing half.

    Attributes:
        step: The step.
        price: The price it would send, or ``None`` for an order that carries none, such as
            a market buy or a trailing stop.
        cash: The cash its buying power or settled cash must cover: the most it can cost, or
            for the crypto API stop-loss buy, which no price caps once triggered, its cost at
            the stop; ``None`` for an order that needs no cash, such as a sell.
    """

    step: Step
    price: Decimal | None
    cash: Decimal | None


@dataclass(frozen=True)
class Unplanned:
    """An order step whose figures couldn't be worked out, and why: its skip reason.

    Attributes:
        step: The step.
        reason: Why, as the step's own skip line would say it.
    """

    step: Step
    reason: str


Plan: TypeAlias = Planned | Unplanned
"""What the confirmation screen shows of one order step."""


def plan_of(step: Step, priced: Callable[[], Figures]) -> Plan:
    """Plan ``step`` from its pricing half; a skip there is the plan's reason.

    Only the tool's own skip is caught, so a failed read reads ``<what> not read, <error
    kind>``; any other error passes, as it would at the step.

    Args:
        step: The step planned.
        priced: The step's pricing half, giving its price and cash need from reads made now.

    Returns:
        The step's figures, or why it has none.
    """
    try:
        price, cash = priced()
    except Skip as skip:
        return Unplanned(step, skip.reason)
    return Planned(step, price, cash)


def planned_line(plan: Plan) -> str:
    """Word one step's plan for the confirmation screen.

    Args:
        plan: The step's plan.

    Returns:
        ``planned <step>: price <price>, cash need <cash>``, each figure in fixed point or
        ``none``; or ``planned <step>: <reason>``.
    """
    head = f"{PLANNED_PREFIX}{plan.step.name}: "
    if isinstance(plan, Unplanned):
        return head + plan.reason
    return f"{head}price {_figure(plan.price)}, cash need {_figure(plan.cash)}"


def _figure(value: Decimal | None) -> str:
    return NO_FIGURE if value is None else f"{value:f}"


def round_trip_budget(trips: int) -> str:
    """Word the round-trip budget line: how many stock round trips the day trades allow."""
    noun = "stock round trip" if trips == 1 else "stock round trips"
    return f"{ROUND_TRIP_BUDGET_PREFIX}{trips} {noun}"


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
            bank transfers move money in, or ``None`` for no line.
        round_trips: How many stock round trips the day trades allow, or ``None`` for no
            line, when the stock orders don't run.
        plans: Each chosen order step's plan, in table order; no note line without one.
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
    round_trips: int | None = None
    plans: Sequence[Plan] = ()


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
    if confirmation.round_trips is not None:
        lines.append(round_trip_budget(confirmation.round_trips))
    if confirmation.plans:
        lines += [PLANNED_NOTE, *(planned_line(plan) for plan in confirmation.plans)]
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
