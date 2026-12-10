"""The bank transfers' shared checks: the bank link both use, its routing, and their record words.

The $1 deposit and the $1 withdrawal each go through the one usable linked bank account, and
each is skipped when that link is linked to the gate account or names no account, since only a
transfer for another account shows whether Robinhood took the account number sent
(:func:`transfer_link`). Both word the account their record names with the same words, such as
:data:`ACCOUNT_MATCHES`, and both name a failed send with :func:`transfer_error`.
"""

from collections.abc import Sequence
from typing import Final

import httpx2

from greenrobin_stocks import BankAccount, Client
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.gate import Armed
from tests.integration.final_gate.output import (
    DECLINED,
    GateAccount,
    Outcome,
    Ran,
    error_kind,
    reason_line,
    rejected,
    skipped,
)
from tests.integration.final_gate.sending import NotSent
from tests.integration.final_gate.transfer_result import (
    CHECK_HISTORY,
    TRANSFER_NOT_SENT,
    FailedSend,
    Transferred,
    TransferSkip,
    failed_send,
)

ACCOUNT_MATCHES: Final = "sent, account matches"
ACCOUNT_DIFFERS: Final = "sent, account differs"
ACCOUNT_NOT_SHOWN: Final = "sent, account not shown"
NO_RECORD: Final = "sent, no record"
LINKS_NOT_READ: Final = "linked bank accounts not read"
NO_SINGLE_LINK: Final = "no single linked bank account"
LINKED_TO_GATE_ACCOUNT: Final = "bank link is linked to the gate account"
LINKED_ACCOUNT_NOT_SHOWN: Final = "bank link's account not shown"


def sent(words: str) -> Outcome:
    """Give a bank transfer's outcome once it was sent: run only when its account matches.

    Any other record leaves unshown which account the money went to or left, so the step
    keeps the passing tag in place and its line ends with :data:`CHECK_HISTORY`.
    """
    if words == ACCOUNT_MATCHES:
        return Outcome(words)
    return Outcome(f"{words}; {CHECK_HISTORY}", Ran.UNCONFIRMED)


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


def transfer_error(exc: Exception, window: Armed | None, account: GateAccount) -> Transferred:
    """Give how a bank transfer ended whose call raised, by ``failed_send``'s rule.

    Args:
        exc: What the transfer call raised.
        window: The approval window the call ran in, or ``None`` when it raised before it.
        account: The gate account, whose number and the listing's other numbers the reason
            line masks.

    Returns:
        ``rejected`` on Robinhood's refusal, which leaves the step's question open;
        ``skipped, not sent`` when nothing reached Robinhood; else ``unconfirmed``, the
        transfer possibly made, its line ending with :data:`CHECK_HISTORY`. None of these
        counts as run. The reason line follows when Robinhood sent one.
    """
    match failed_send(exc, window):
        case FailedSend.REFUSED:
            outcome = Outcome(rejected(exc), Ran.UNANSWERED)
            return Transferred(outcome, reason_line(exc, account))
        case FailedSend.NOT_SENT:
            return Transferred(skipped(f"{TRANSFER_NOT_SENT}, {error_kind(exc)}"))
        case FailedSend.NOT_SENT_AFTER_EARLIER | FailedSend.POSSIBLY_SENT:
            # A bank transfer sends one request, so nothing went out before the failed one.
            words = f"unconfirmed, {error_kind(exc)}; {CHECK_HISTORY}"
            return Transferred(Outcome(words, Ran.UNCONFIRMED), reason_line(exc, account))


def not_sent(failed: NotSent, account: GateAccount) -> Transferred:
    """Give how a bank transfer ended that gave no answer: declined, or by :func:`transfer_error`."""
    if failed.error is None:
        return Transferred(DECLINED)
    return transfer_error(failed.error, failed.window, account)


def transfer_link(client: Client, account_number: str) -> str | TransferSkip:
    """Read the bank links and give the one a transfer with the gate account goes through.

    Returns:
        The ``url`` of the one usable link (:func:`usable_link`) when it is linked to another
        account; otherwise why the transfer is skipped: :data:`LINKS_NOT_READ`,
        :data:`NO_SINGLE_LINK` or :func:`routing_unproven`'s reason.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    links = attempt(client.get_linked_bank_accounts, lambda _exc: None)
    if links is None:
        return TransferSkip(LINKS_NOT_READ)
    link = usable_link(links)
    if link is None or link.url is None:
        return TransferSkip(NO_SINGLE_LINK)
    unproven = routing_unproven(link, account_number)
    return link.url if unproven is None else TransferSkip(unproven)
