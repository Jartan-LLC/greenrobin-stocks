"""The final gate's $1 deposit: one $1 deposit into the gate account, sent once and never again.

The final gate allows one $1 deposit. It is made with ``account_number``, so its record shows
whether Robinhood took the account number sent as ``account_id``. That proves the routing only
when the gate account is other than the one the bank link is linked to, so the step is skipped
when the link names the gate account or names no account. The deposit goes through the linked
bank account when exactly one is usable, behind the same approval screen and typed approval as
every order. The gate is armed with its resend refused, so a request that got a 401, timed out
or got no readable answer is never sent again: the transfer may have been made. Such a deposit
is ``unconfirmed``. Robinhood's 4xx refusal is ``rejected``, which doesn't show where the money
would have gone. Neither counts as run, so a pass leaves the passing tag in place. No
value of the record reaches a step line: an outcome holds only fixed words, an error's class
and its HTTP status. No outcome stops the run.
"""

from decimal import Decimal
from typing import Final

from greenrobin_stocks import BankTransfer, FullLoginRequiredError
from tests.integration.final_gate.bank_link import (
    ACCOUNT_DIFFERS,
    ACCOUNT_MATCHES,
    ACCOUNT_NOT_SHOWN,
    NO_RECORD,
    transfer_error,
    transfer_link,
)
from tests.integration.final_gate.gate import Armed, Declined
from tests.integration.final_gate.output import (
    DECLINED,
    Outcome,
    skipped,
)
from tests.integration.final_gate.steps import Step
from tests.integration.final_gate.transfer_result import TransferContext, Transferred, TransferSkip

DEPOSIT_AMOUNT: Final = Decimal(1)
"""The deposit's amount in dollars, which the library sends as ``amount=1``."""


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


def run_deposit(step: Step, context: TransferContext) -> Transferred:
    """Run the deposit step: read the links, arm the gate, deposit once.

    Args:
        step: The deposit's row of the step table.
        context: The run's collaborators; its gate account is the account the money goes into.

    Returns:
        How the step ended. It is skipped, with nothing sent, when the link's account isn't
        another account. The deposit method is called at most once, whatever happens to it.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    client, gate, account = context.client, context.gate, context.account
    link = transfer_link(client, account.number)
    if isinstance(link, TransferSkip):
        return Transferred(skipped(link.reason))
    context.check_terminal()
    window: Armed | None = None
    try:
        with gate.armed(
            account.screen(step.name), resend=False, on_approve=context.on_approve
        ) as window:
            record = client.deposit_funds_to_robinhood_account(
                link, DEPOSIT_AMOUNT, account_number=account.number
            )
    except Declined:
        return Transferred(DECLINED)
    except FullLoginRequiredError:
        raise
    except Exception as exc:
        return transfer_error(exc, window, account)
    return Transferred(Outcome(deposit_outcome(record, account.number)))
