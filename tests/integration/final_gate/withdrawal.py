"""The final gate's $1 withdrawal from the default account, sent once and never again.

As for the deposit, with a gate account other than the default the step checks that the
library refuses a withdrawal naming it (:func:`check_withdrawal`), reading no cash since nothing
can move, and the transfer section then sends the $1 on the default account, on a row of its
own, through :func:`run_withdrawal`.

It is made with ``account_number`` to the one usable bank link (``bank_link.transfer_link``),
and skipped without one. It is also skipped unless the account's
``cash_available_for_withdrawal`` and its settled cash, ``cash`` less ``unsettled_funds``, each
cover $1. Both are read because neither field is known to leave out cash an instant deposit made
available but not yet settled.

The gate is armed with its resend refused, as for the deposit, so the request is never sent
twice, and a failure other than Robinhood's refusal, a 4xx other than a 408 or 409, is
``unconfirmed``, as the deposit's is. Afterwards the bank transfers are read and the
withdrawal's record found by its id: an ``account_id`` or ``account`` naming the account it was
made on passes; one naming another account stops the run, as the deposit's does, since Robinhood
recorded the withdrawal against an account the run didn't name. The record doesn't show which
account the money moved through. The step fails when the transfers can't be read back, or the
record isn't found or names no account in either form.

As for the deposit, no value of a record reaches a step line.
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import Final

from greenrobin_stocks import Account, BankTransfer, Client, FullLoginRequiredError
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.bank_link import (
    ACCOUNT_DIFFERS,
    ACCOUNT_MATCHES,
    ACCOUNT_NOT_SHOWN,
    NO_RECORD,
    ROUTING_NOTE,
    TransferCall,
    account_number_in,
    not_sent,
    refusal_check,
    sent,
    transfer_link,
)
from tests.integration.final_gate.output import (
    error_kind,
    skipped,
)
from tests.integration.final_gate.safeguards import (
    settled_cash,
)
from tests.integration.final_gate.sending import NotSent
from tests.integration.final_gate.steps import Step
from tests.integration.final_gate.transfer_result import (
    GoesOn,
    NeedsFullLogin,
    Stops,
    TransferContext,
    Transferred,
    TransferSkip,
    send_transfer,
)

WITHDRAWAL_AMOUNT: Final = Decimal(1)
"""The withdrawal's amount in dollars, which the library sends as ``amount=1``."""

CASH_NOT_READ: Final = "withdrawable cash not read"
CASH_SHORT: Final = "cash available for withdrawal short of $1"
NOT_READ_BACK: Final = "sent, not read back"
NOT_FOUND: Final = "sent, not found when read back"
OTHER_ACCOUNT: Final = "withdrawn from another account"
"""The stop's cause when the record read back names an account other than the one it was made on."""


def withdrawable(account: Account) -> bool:
    """Tell whether the account the withdrawal is made on can give $1 to its bank.

    Args:
        account: That account, read just before the withdrawal.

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
        account_number: The number of the account the withdrawal was made on.

    Returns:
        :data:`ACCOUNT_DIFFERS` when its ``account_id`` or the number in its ``account`` URL
        is another account's; :data:`ACCOUNT_MATCHES` when one names ``account_number`` and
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


def run_withdrawal(step: Step, context: TransferContext) -> Transferred:
    """Withdraw $1 from the default account once, then read it back.

    Args:
        step: The withdrawal's row of the step table, or the default account's own row.
        context: The run's collaborators; its account is the default, the account the money
            leaves.

    Returns:
        How the step ended. The withdrawal method is called at most once, whatever happens
        to it.

    Raises:
        FullLoginRequiredError: The session can't be renewed before the withdrawal is
            answered; the run stops on it. Once it is answered, the step's ``then`` is
            :class:`NeedsFullLogin` instead, so its line says the $1 was sent.
    """
    client, account = context.client, context.account
    ready = _link_or_reason(client, account.number)
    if isinstance(ready, TransferSkip):
        return Transferred(skipped(ready.reason))
    record = send_transfer(
        context,
        account.screen(step.name, notes=(ROUTING_NOTE,)),
        lambda: client.withdraw_funds_to_bank_account(
            ready, WITHDRAWAL_AMOUNT, account_number=account.number
        ),
    )
    if isinstance(record, NotSent):
        return not_sent(record, account)
    if record is None:
        return Transferred(sent(NO_RECORD))
    try:
        return _read_back(client, record, account.number)
    except FullLoginRequiredError as exc:
        # The $1 has left the account: the line says so before the run stops.
        words = f"{NOT_READ_BACK}, {error_kind(exc)}"
        return Transferred(sent(words), then=NeedsFullLogin(exc))


def _read_back(client: Client, record: BankTransfer, account_number: str) -> Transferred:
    transfers = attempt(
        client.get_bank_transfers,
        lambda exc: Transferred(sent(f"{NOT_READ_BACK}, {error_kind(exc)}"), then=GoesOn.FAILS_RUN),
    )
    if isinstance(transfers, Transferred):
        return transfers
    found = _with_id(transfers, record.id)
    if found is None:
        return Transferred(sent(NOT_FOUND), then=GoesOn.FAILS_RUN)
    words = readback_outcome(found, account_number)
    if words == ACCOUNT_DIFFERS:
        return Transferred(sent(words), then=Stops(OTHER_ACCOUNT))
    if words == ACCOUNT_NOT_SHOWN:
        return Transferred(sent(words), then=GoesOn.FAILS_RUN)
    return Transferred(sent(words))


def _with_id(transfers: Sequence[BankTransfer], transfer_id: str | None) -> BankTransfer | None:
    found = [transfer for transfer in transfers if transfer_id and transfer.id == transfer_id]
    return found[0] if len(found) == 1 else None


def _link_or_reason(client: Client, account_number: str) -> str | TransferSkip:
    link = transfer_link(client)
    if isinstance(link, TransferSkip):
        return link
    account = attempt(
        lambda: client.load_account_profile(account_number=account_number), lambda _exc: None
    )
    if account is None:
        return TransferSkip(CASH_NOT_READ)
    return link if withdrawable(account) else TransferSkip(CASH_SHORT)


def check_withdrawal(step: Step, context: TransferContext) -> Transferred:
    """Check that the library refuses a withdrawal from a gate account other than the default.

    It reads no cash, since nothing can move.

    Args:
        step: The withdrawal's row of the step table.
        context: The run's collaborators; its gate account isn't the default.

    Returns:
        ``bank_link.refusal_check``'s result.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    client = context.client
    call = TransferCall(client.withdraw_funds_to_bank_account, WITHDRAWAL_AMOUNT)
    return refusal_check(step, context, call)
