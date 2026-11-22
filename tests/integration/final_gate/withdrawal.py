"""The final gate's $1 withdrawal: one $1 withdrawal from the gate account, sent once and never again.

It is made with ``account_number`` to the one usable bank link, under the deposit's checks:
it is skipped unless the link is linked to an account other than the gate account, so the
transfer's record can show that ``account_id`` routed it. It is also skipped unless the
gate account's ``cash_available_for_withdrawal`` and its settled cash, ``cash`` less
``unsettled_funds``, each cover $1. Both are read because neither field is shown to leave
out cash an instant deposit made available but not yet settled; that premise is unverified.

The gate is armed with its resend refused, as for the deposit, so the request is never sent
twice. Afterwards the bank transfers are read and the withdrawal's record found by its id:
an ``account_id`` or ``account`` naming the gate account passes; one naming another account
stops the run, since money left an account the run didn't name; a record that names no
account in either form, or isn't found, fails the step. Every outcome is fixed text, so no
value of a record reaches a step line.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from greenrobin_stocks import Account, BankTransfer, Client, FullLoginRequiredError
from tests.integration.final_gate.deposit import (
    ACCOUNT_DIFFERS,
    ACCOUNT_MATCHES,
    ACCOUNT_NOT_SHOWN,
    LINKS_NOT_READ,
    NO_RECORD,
    NO_SINGLE_LINK,
    account_number_in,
    routing_unproven,
    usable_link,
)
from tests.integration.final_gate.gate import Declined, Gate
from tests.integration.final_gate.output import (
    DECLINED,
    Screen,
    error_kind,
    rejection_lines,
    skipped,
    step_line,
)
from tests.integration.final_gate.safeguards import settled_cash
from tests.integration.final_gate.steps import Step

WITHDRAWAL_AMOUNT: Final = Decimal(1)
"""The withdrawal's amount in dollars, which the library sends as ``amount=1``."""

CASH_NOT_READ: Final = "withdrawable cash not read"
CASH_SHORT: Final = "cash available for withdrawal short of $1"
NOT_READ_BACK: Final = "sent, not read back"
NOT_FOUND: Final = "sent, not found when read back"
OTHER_ACCOUNT: Final = "withdrawn from another account"
"""The stop's cause when the record read back names an account other than the gate's."""


@dataclass(frozen=True)
class Withdrawn:
    """What the withdrawal step printed, and what it means for the run.

    Attributes:
        lines: The step line, and the reason line after a refusal Robinhood answered.
        failed: Whether the step failed: the transfers not read back, the record not among
            them, or the record naming no account.
        stop: The stop's cause when the record names another account; ``None`` otherwise.
    """

    lines: list[str]
    failed: bool = False
    stop: str | None = None


@dataclass(frozen=True)
class _Skip:
    reason: str


def withdrawable(account: Account) -> bool:
    """Tell whether the gate account can give $1 to its bank.

    Args:
        account: The gate account, read just before the withdrawal.

    Returns:
        ``True`` when both its ``cash_available_for_withdrawal`` and its settled cash are
        known and at least :data:`WITHDRAWAL_AMOUNT`.
    """
    available, settled = account.cash_available_for_withdrawal, settled_cash(account)
    return (
        available is not None
        and settled is not None
        and available >= WITHDRAWAL_AMOUNT
        and settled >= WITHDRAWAL_AMOUNT
    )


def readback_outcome(record: BankTransfer, account_number: str) -> str:
    """Word which account the record read back names.

    Args:
        record: The withdrawal's record, as the bank transfers read gives it.
        account_number: The gate account's number.

    Returns:
        :data:`ACCOUNT_DIFFERS` when its ``account_id`` or the number in its ``account`` URL
        is another account's; :data:`ACCOUNT_MATCHES` when one names the gate account and
        none another; :data:`ACCOUNT_NOT_SHOWN` when neither names an account.
    """
    account_id: object = record.raw.get("account_id")
    named = [
        number
        for number in (
            account_id if isinstance(account_id, str) and account_id else None,
            account_number_in(record.raw.get("account")),
        )
        if number is not None
    ]
    if not named:
        return ACCOUNT_NOT_SHOWN
    return ACCOUNT_MATCHES if all(number == account_number for number in named) else ACCOUNT_DIFFERS


def run_withdrawal(  # noqa: PLR0913 -- the run's collaborators the step needs
    step: Step,
    *,
    client: Client,
    gate: Gate,
    account_number: str,
    account_type: str,
    check_terminal: Callable[[], None],
) -> Withdrawn:
    """Run the withdrawal step: read the links and the cash, withdraw once, read it back.

    Args:
        step: The withdrawal's row of the step table.
        client: The run's client, every non-GET request through ``gate``.
        gate: The approval gate.
        account_number: The gate account's number, the account the money leaves.
        account_type: The gate account's type, which the approval screen shows.
        check_terminal: The run's first-arm check that its input is a terminal.

    Returns:
        What the step printed and means. The withdrawal method is called at most once,
        whatever happens to it.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    ready = _link_or_reason(client, account_number)
    if isinstance(ready, _Skip):
        return Withdrawn([step_line(step.name, skipped(ready.reason))])
    check_terminal()
    screen = Screen(step.name, account_type, account_number, None, cancel_at_once=False)
    try:
        with gate.armed(screen, resend=False):
            record = client.withdraw_funds_to_bank_account(
                ready, WITHDRAWAL_AMOUNT, account_number=account_number
            )
    except Declined:
        return Withdrawn([step_line(step.name, DECLINED)])
    except FullLoginRequiredError:
        raise
    except Exception as exc:
        return Withdrawn(rejection_lines(step.name, exc, account_number))
    if record is None:
        return Withdrawn([step_line(step.name, NO_RECORD)])
    return _read_back(step, client, record, account_number)


def _read_back(step: Step, client: Client, record: BankTransfer, account_number: str) -> Withdrawn:
    try:
        transfers = client.get_bank_transfers()
    except FullLoginRequiredError:
        raise
    except Exception as exc:
        return Withdrawn([step_line(step.name, f"{NOT_READ_BACK}, {error_kind(exc)}")], failed=True)
    found = _with_id(transfers, record.id)
    if found is None:
        return Withdrawn([step_line(step.name, NOT_FOUND)], failed=True)
    outcome = readback_outcome(found, account_number)
    line = [step_line(step.name, outcome)]
    if outcome == ACCOUNT_DIFFERS:
        return Withdrawn(line, stop=OTHER_ACCOUNT)
    return Withdrawn(line, failed=outcome == ACCOUNT_NOT_SHOWN)


def _with_id(transfers: Sequence[BankTransfer], transfer_id: str | None) -> BankTransfer | None:
    found = [transfer for transfer in transfers if transfer_id and transfer.id == transfer_id]
    return found[0] if len(found) == 1 else None


def _link_or_reason(client: Client, account_number: str) -> str | _Skip:
    try:
        links = client.get_linked_bank_accounts()
    except FullLoginRequiredError:
        raise
    except Exception:
        return _Skip(LINKS_NOT_READ)
    link = usable_link(links)
    if link is None or link.url is None:
        return _Skip(NO_SINGLE_LINK)
    unproven = routing_unproven(link, account_number)
    if unproven is not None:
        return _Skip(unproven)
    try:
        account = client.load_account_profile(account_number=account_number)
    except FullLoginRequiredError:
        raise
    except Exception:
        return _Skip(CASH_NOT_READ)
    return link.url if withdrawable(account) else _Skip(CASH_SHORT)
