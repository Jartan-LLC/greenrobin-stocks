"""The final gate's $1 deposit: one $1 deposit into the gate account, sent once and never again.

The final gate allows one $1 deposit. It is made with ``account_number``, so its record shows
whether Robinhood took the account number sent as ``account_id``. That proves the routing only
when the gate account is other than the one the bank link is linked to, so the step is skipped
when the link names the gate account or names no account. The deposit goes through the linked
bank account when exactly one is usable, behind the same approval screen and typed approval as
every order. The gate is armed with its resend refused, so a request that got a 401, timed out
or got no readable answer is never sent again: the transfer may have been made. Such a deposit
is ``unconfirmed``, which doesn't count as run, so a pass leaves the passing tag in place. No
value of the record reaches a step line: an outcome holds only fixed words, an error's class
and its HTTP status. No outcome stops the run.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

import httpx2

from greenrobin_stocks import BankAccount, BankTransfer, Client, FullLoginRequiredError
from tests.integration.final_gate.gate import Declined, Gate
from tests.integration.final_gate.output import (
    DECLINED,
    Outcome,
    Screen,
    reason_line,
    rejected,
    skipped,
    unconfirmed,
)
from tests.integration.final_gate.safeguards import is_refusal
from tests.integration.final_gate.steps import Step

DEPOSIT_AMOUNT: Final = Decimal(1)
"""The deposit's amount in dollars, which the library sends as ``amount=1``."""

ACCOUNT_MATCHES: Final = "sent, account matches"
ACCOUNT_DIFFERS: Final = "sent, account differs"
ACCOUNT_NOT_SHOWN: Final = "sent, account not shown"
NO_RECORD: Final = "sent, no record"
LINKS_NOT_READ: Final = "linked bank accounts not read"
NO_SINGLE_LINK: Final = "no single linked bank account"
LINKED_TO_GATE_ACCOUNT: Final = "bank link is linked to the gate account"
LINKED_ACCOUNT_NOT_SHOWN: Final = "bank link's account not shown"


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


def linked_account_number(link: BankAccount) -> str | None:
    """Read the number of the brokerage account a bank link is linked to.

    Args:
        link: The bank link.

    Returns:
        The number in the link's ``account`` URL, as :func:`account_number_in` reads it.
    """
    return account_number_in(link.account)


def account_number_in(url: object) -> str | None:
    """Read the account number in a brokerage account's URL.

    Args:
        url: A record's ``account`` value.

    Returns:
        The number when ``url`` is text whose path is ``/accounts/<number>/``; ``None`` for
        anything else.
    """
    try:
        path = httpx2.URL(url).path if isinstance(url, str) else ""
    except httpx2.InvalidURL:
        return None
    match [segment for segment in path.split("/") if segment]:
        case ["accounts", number]:
            return number
        case _:
            return None


def routing_unproven(link: BankAccount, account_number: str) -> str | None:
    """Say why a deposit through ``link`` would not show that ``account_id`` routes the money.

    Args:
        link: The bank link the deposit would go through.
        account_number: The gate account's number.

    Returns:
        :data:`LINKED_TO_GATE_ACCOUNT` when the link is linked to the gate account,
        :data:`LINKED_ACCOUNT_NOT_SHOWN` when its ``account`` names no account, and ``None``
        when it is linked to another account.
    """
    linked = linked_account_number(link)
    if linked is None:
        return LINKED_ACCOUNT_NOT_SHOWN
    return LINKED_TO_GATE_ACCOUNT if linked == account_number else None


@dataclass(frozen=True)
class Transferred:
    """How a transfer step ended, and what that means for the run.

    Attributes:
        outcome: The step's outcome, which its step line words.
        reason: The reason line after a refusal Robinhood answered; ``None`` otherwise.
        failed: Whether the step failed: for the withdrawal, the transfers not read back,
            the record not among them, or the record naming no account.
        stop: The stop's cause when the withdrawal's record names another account; ``None``
            otherwise.
    """

    outcome: str | Outcome
    reason: str | None = None
    failed: bool = False
    stop: str | None = None


def transfer_error(exc: Exception, account_number: str) -> Transferred:
    """Give how a transfer ended whose call raised after its approval.

    Args:
        exc: What the transfer call raised.
        account_number: The gate account's number, masked as ``{id}`` in the reason line.

    Returns:
        ``rejected`` on Robinhood's 4xx refusal, its answer that nothing was made. Any other
        error, a 5xx answer included, leaves the transfer possibly made, so its outcome is
        ``unconfirmed`` and the step doesn't count as run. The reason line follows when
        Robinhood sent one.
    """
    outcome = rejected(exc) if is_refusal(exc) else unconfirmed(exc)
    return Transferred(outcome, reason_line(exc, account_number))


@dataclass(frozen=True)
class TransferSkip:
    """Why a transfer is skipped with nothing sent.

    Attributes:
        reason: The reason its step line gives.
    """

    reason: str


def transfer_link(client: Client, account_number: str) -> str | TransferSkip:
    """Read the bank links and give the one a transfer with the gate account goes through.

    The deposit and the withdrawal both call it, so they go through the same link checks.

    Args:
        client: The run's client.
        account_number: The gate account's number.

    Returns:
        The ``url`` of the one usable link (:func:`usable_link`) when it is linked to another
        account; otherwise why the transfer is skipped: :data:`LINKS_NOT_READ`,
        :data:`NO_SINGLE_LINK` or :func:`routing_unproven`'s reason.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    try:
        links = client.get_linked_bank_accounts()
    except FullLoginRequiredError:
        raise
    except Exception:
        return TransferSkip(LINKS_NOT_READ)
    link = usable_link(links)
    if link is None or link.url is None:
        return TransferSkip(NO_SINGLE_LINK)
    unproven = routing_unproven(link, account_number)
    return link.url if unproven is None else TransferSkip(unproven)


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
) -> Transferred:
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
        How the step ended. It is skipped, with nothing sent, when the link's account isn't
        another account. The deposit method is called at most once, whatever happens to it.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    link = transfer_link(client, account_number)
    if isinstance(link, TransferSkip):
        return Transferred(skipped(link.reason))
    check_terminal()
    screen = Screen(step.name, account_type, account_number, None, cancel_at_once=False)
    try:
        with gate.armed(screen, resend=False):
            record = client.deposit_funds_to_robinhood_account(
                link, DEPOSIT_AMOUNT, account_number=account_number
            )
    except Declined:
        return Transferred(DECLINED)
    except FullLoginRequiredError:
        raise
    except Exception as exc:
        return transfer_error(exc, account_number)
    return Transferred(deposit_outcome(record, account_number))
