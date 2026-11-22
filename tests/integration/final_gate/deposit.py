"""The final gate's $1 deposit: one $1 deposit into the gate account, sent once and never again.

The final gate allows one $1 deposit. It is made with ``account_number``, so its record shows
whether Robinhood took the account number sent as ``account_id``. That proves the routing only
when the gate account is other than the one the bank link is linked to, which the run sheet
requires and nothing here checks. The deposit goes through the linked bank account when
exactly one is usable, behind the same approval screen and typed approval as every order. The
gate is armed with its resend refused, so a request that got a 401, timed out or got no
readable answer is never sent again: the transfer may have been made. Every outcome is fixed
text, so no value of the record reaches a step line, and none of them stops the run.
"""

from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Final

from greenrobin_stocks import BankAccount, BankTransfer, Client, FullLoginRequiredError
from tests.integration.final_gate.gate import Declined, Gate
from tests.integration.final_gate.output import (
    DECLINED,
    Screen,
    reason_line,
    rejected,
    skipped,
    step_line,
)
from tests.integration.final_gate.steps import Step

DEPOSIT_AMOUNT: Final = Decimal(1)
"""The deposit's amount in dollars, which the library sends as ``amount=1``."""

ACCOUNT_MATCHES: Final = "sent, account matches"
ACCOUNT_DIFFERS: Final = "sent, account differs"
ACCOUNT_NOT_SHOWN: Final = "sent, account not shown"
NO_RECORD: Final = "sent, no record"
LINKS_NOT_READ: Final = "linked bank accounts not read"
NO_SINGLE_LINK: Final = "no single linked bank account"


def usable_link(links: Sequence[BankAccount]) -> BankAccount | None:
    """Pick the one bank link a deposit can go through.

    Args:
        links: The login's linked bank accounts, unlinked ones included.

    Returns:
        The only link with a ``url``, no ``unlinked_at`` and ``verified`` true; ``None``
        when there is none or more than one. A ``verified`` Robinhood didn't send isn't
        usable.
    """
    usable = [
        link for link in links if link.url and link.unlinked_at is None and link.verified is True
    ]
    return usable[0] if len(usable) == 1 else None


def deposit_outcome(record: BankTransfer | None, account_number: str) -> str:
    """Word what the deposit's record shows of the account it went into.

    Args:
        record: The record Robinhood sent back, or ``None`` when it sent none.
        account_number: The gate account's number.

    Returns:
        :data:`ACCOUNT_MATCHES` when the record's ``account_id`` is the gate account's
        number, :data:`ACCOUNT_NOT_SHOWN` when it is absent or null,
        :data:`ACCOUNT_DIFFERS` for any other value, and :data:`NO_RECORD` without a
        record. The value itself is never part of the outcome.
    """
    if record is None:
        return NO_RECORD
    shown = record.raw.get("account_id")
    if shown is None:
        return ACCOUNT_NOT_SHOWN
    return ACCOUNT_MATCHES if shown == account_number else ACCOUNT_DIFFERS


def run_deposit(  # noqa: PLR0913 -- the run's collaborators the step needs
    step: Step,
    *,
    client: Client,
    gate: Gate,
    account_number: str,
    account_type: str,
    check_terminal: Callable[[], None],
) -> list[str]:
    """Run the deposit step: read the links, arm the gate, deposit once.

    Args:
        step: The deposit's row of the step table.
        client: The run's client, every non-GET request through ``gate``.
        gate: The approval gate.
        account_number: The gate account's number, the account the money goes into.
        account_type: The gate account's type, which the approval screen shows.
        check_terminal: The run's first-arm check that its input is a terminal; it raises
            the run's stop when it isn't.

    Returns:
        The step line, followed by the reason line after a refusal Robinhood answered.
        The deposit method is called at most once, whatever happens to it.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    try:
        links = client.get_linked_bank_accounts()
    except FullLoginRequiredError:
        raise
    except Exception:
        return [step_line(step.name, skipped(LINKS_NOT_READ))]
    link = usable_link(links)
    if link is None or link.url is None:
        return [step_line(step.name, skipped(NO_SINGLE_LINK))]
    check_terminal()
    screen = Screen(step.name, account_type, account_number, None, cancel_at_once=False)
    try:
        with gate.armed(screen, resend=False):
            record = client.deposit_funds_to_robinhood_account(
                link.url, DEPOSIT_AMOUNT, account_number=account_number
            )
    except Declined:
        return [step_line(step.name, DECLINED)]
    except FullLoginRequiredError:
        raise
    except Exception as exc:
        reason = reason_line(exc, account_number)
        return [step_line(step.name, rejected(exc)), *([reason] if reason else [])]
    return [step_line(step.name, deposit_outcome(record, account_number))]
