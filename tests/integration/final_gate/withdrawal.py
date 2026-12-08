"""The final gate's $1 withdrawal from the gate account, sent once and never again.

It is made with ``account_number`` to the one usable bank link, through the deposit's link
checks (``transfer_link``): it is skipped unless the link is linked to an account other than
the gate account, so the transfer's record can show that ``account_id`` routed it. It is also
skipped unless the gate account's ``cash_available_for_withdrawal`` and its settled cash,
``cash`` less ``unsettled_funds``, each cover $1. Both are read because neither field is known
to leave out cash an instant deposit made available but not yet settled.

The gate is armed with its resend refused, as for the deposit, so the request is never sent
twice, and a failure other than Robinhood's 4xx refusal is ``unconfirmed``, as the deposit's
is. Afterwards the bank transfers are read and the withdrawal's record found by its id:
an ``account_id`` or ``account`` naming the gate account passes; one naming another account
stops the run, since money left an account the run didn't name. The step fails when the
transfers can't be read back, or the record isn't found or names no account in either form.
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
    account_number_in,
    transfer_error,
    transfer_link,
)
from tests.integration.final_gate.gate import Armed, Declined
from tests.integration.final_gate.output import (
    DECLINED,
    Outcome,
    error_kind,
    skipped,
)
from tests.integration.final_gate.safeguards import settled_cash
from tests.integration.final_gate.steps import Step
from tests.integration.final_gate.transfer_result import (
    CHECK_HISTORY,
    GoesOn,
    NeedsFullLogin,
    Stops,
    TransferContext,
    Transferred,
    TransferSkip,
)

WITHDRAWAL_AMOUNT: Final = Decimal(1)
"""The withdrawal's amount in dollars, which the library sends as ``amount=1``."""

CASH_NOT_READ: Final = "withdrawable cash not read"
CASH_SHORT: Final = "cash available for withdrawal short of $1"
NOT_READ_BACK: Final = "sent, not read back"
NOT_FOUND: Final = "sent, not found when read back"
OTHER_ACCOUNT: Final = "withdrawn from another account"
"""The stop's cause when the record read back names an account other than the gate's."""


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


def run_withdrawal(step: Step, context: TransferContext) -> Transferred:
    """Run the withdrawal step: read the links and the cash, withdraw once, read it back.

    Args:
        step: The withdrawal's row of the step table.
        context: The run's collaborators; its gate account is the account the money leaves.

    Returns:
        How the step ended. The withdrawal method is called at most once, whatever happens
        to it.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    client, gate, account = context.client, context.gate, context.account
    ready = _link_or_reason(client, account.number)
    if isinstance(ready, TransferSkip):
        return Transferred(skipped(ready.reason))
    context.check_terminal()
    window: Armed | None = None
    try:
        with gate.armed(
            account.screen(step.name), resend=False, on_approve=context.on_approve
        ) as window:
            record = client.withdraw_funds_to_bank_account(
                ready, WITHDRAWAL_AMOUNT, account_number=account.number
            )
    except Declined:
        return Transferred(DECLINED)
    except FullLoginRequiredError:
        raise
    except Exception as exc:
        return transfer_error(exc, window, account)
    if record is None:
        return Transferred(Outcome(NO_RECORD))
    try:
        return _read_back(client, record, account.number)
    except FullLoginRequiredError as exc:
        # The $1 has left the account: the line says so before the run stops.
        words = f"{NOT_READ_BACK}, {error_kind(exc)}; {CHECK_HISTORY}"
        return Transferred(Outcome(words), then=NeedsFullLogin(exc))


def _read_back(client: Client, record: BankTransfer, account_number: str) -> Transferred:
    transfers = attempt(
        client.get_bank_transfers,
        lambda exc: Transferred(
            Outcome(f"{NOT_READ_BACK}, {error_kind(exc)}"), then=GoesOn.FAILS_RUN
        ),
    )
    if isinstance(transfers, Transferred):
        return transfers
    found = _with_id(transfers, record.id)
    if found is None:
        return Transferred(Outcome(NOT_FOUND), then=GoesOn.FAILS_RUN)
    words = readback_outcome(found, account_number)
    if words == ACCOUNT_DIFFERS:
        return Transferred(Outcome(words), then=Stops(OTHER_ACCOUNT))
    if words == ACCOUNT_NOT_SHOWN:
        return Transferred(Outcome(words), then=GoesOn.FAILS_RUN)
    return Transferred(Outcome(words))


def _with_id(transfers: Sequence[BankTransfer], transfer_id: str | None) -> BankTransfer | None:
    found = [transfer for transfer in transfers if transfer_id and transfer.id == transfer_id]
    return found[0] if len(found) == 1 else None


def _link_or_reason(client: Client, account_number: str) -> str | TransferSkip:
    link = transfer_link(client, account_number)
    if isinstance(link, TransferSkip):
        return link
    account = attempt(
        lambda: client.load_account_profile(account_number=account_number), lambda _exc: None
    )
    if account is None:
        return TransferSkip(CASH_NOT_READ)
    return link if withdrawable(account) else TransferSkip(CASH_SHORT)
