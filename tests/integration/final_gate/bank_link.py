"""The bank transfers' shared checks: the account and the bank link both use, and their words.

The library accepts only the login's default account for a bank deposit or withdrawal, and
refuses any other before sending. So the $1 deposit and the $1 withdrawal move money only in the
default account (:func:`bank_default`, by the library's rule, :func:`default_account`). With a
gate account other than the default, each step first checks that refusal instead
(:func:`refusal_check`): its screen shows the call, approved as an order is, and the call runs
with the gate refusing every request but a read, so nothing can leave even if the library tried
to. Both go through the one usable linked bank account (:func:`transfer_link`), word the account
their record names by the library's own rule (:func:`account_outcome`), and name a failed send
with :func:`transfer_error`.

Which account the money moves through isn't verified: the app doesn't show which brokerage
account a linked bank account belongs to, and the link's record names none of the listed
accounts. Each transfer's screen says so (:data:`ROUTING_NOTE`).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Protocol, cast

import httpx2

from greenrobin_stocks import (
    Account,
    BankAccount,
    BankTransfer,
    Client,
    DefaultAccountError,
    FullLoginRequiredError,
    UnexpectedResponseError,
)
from greenrobin_stocks._accounts import account_url_segment
from greenrobin_stocks._banking._transfers.routines import (
    NOT_DEFAULT_MESSAGE,
    _names_another_bank_account,
)
from greenrobin_stocks._request import JSONValue
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.gate import Armed
from tests.integration.final_gate.output import (
    ACCOUNT_MASK,
    DECLINED,
    NO_REQUEST_NOTE,
    RAISED_BEFORE_SENDING,
    GateAccount,
    Outcome,
    Ran,
    error_kind,
    listing_labels,
    note_screen,
    reason_line,
    rejected,
    skipped,
)
from tests.integration.final_gate.sending import NotSent
from tests.integration.final_gate.step_end import StepEnd, Stops
from tests.integration.final_gate.steps import Step
from tests.integration.final_gate.transfer_result import (
    CHECK_HISTORY,
    TRANSFER_NOT_SENT,
    FailedSend,
    TransferContext,
    TransferSkip,
    failed_send,
)

ACCOUNT_MATCHES: Final = "sent, account matches"
ACCOUNT_DIFFERS: Final = "sent, account differs"
ACCOUNT_NOT_SHOWN: Final = "sent, account not shown"
NO_RECORD: Final = "sent, no record"
LINKS_NOT_READ: Final = "linked bank accounts not read"
NO_SINGLE_LINK: Final = "no single linked bank account"
NO_SINGLE_DEFAULT: Final = "no single default account"
"""Why no bank transfer is made: the listing gives no single default, as the library reads it."""
NO_DEFAULT_NUMBER: Final = "default account has no number"
ANSWERED: Final = "answered instead of raising"
NOT_DEFAULT_ANSWERED: Final = "library answered a transfer naming another account"
"""The stop's cause when a refusal check's call returns: the library didn't refuse it."""
ROUTING_UNVERIFIED: Final = "which account the money moves through isn't verified"
ROUTING_NOTE: Final = (
    "which account a bank transfer moves money through isn't verified: check the app's transfer "
    "history first, as the run sheet's Before you start says"
)
"""The fixed line on every bank transfer's screen that sends money, holding no account value."""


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


def account_outcome(record: BankTransfer, account_number: str) -> str:
    """Word which account a bank transfer's record names, by the library's rule for its reply.

    The rule is the one the library refuses a transfer's reply by: the record's ``account_id``,
    and the account segment of its ``account`` URL as sent, letter case ignored; a value that
    isn't a string counts as another account.

    Args:
        record: The transfer's record, as the transfer call returned it or a read gave it.
        account_number: The number of the account the transfer was made on.

    Returns:
        :data:`ACCOUNT_DIFFERS` when either form names another account; otherwise
        :data:`ACCOUNT_MATCHES` when one names ``account_number``, and
        :data:`ACCOUNT_NOT_SHOWN` when neither names an account. The value itself is never
        part of the outcome.
    """
    if _names_another_bank_account(record.raw, account_number):
        return ACCOUNT_DIFFERS
    url = record.raw.get("account")
    named = record.raw.get("account_id") is not None or (
        isinstance(url, str) and account_url_segment(url) is not None
    )
    return ACCOUNT_MATCHES if named else ACCOUNT_NOT_SHOWN


def refused_for_another_account(error: Exception | None, account_number: str) -> bool:
    """Tell whether the library refused a transfer's success reply naming another account.

    The library refuses a 2xx reply naming an account other than the one the transfer named with
    ``UnexpectedResponseError``, the reply as its ``body``. The money may have moved in that
    account, so the run stops on it as on a record naming another account.

    Args:
        error: What the transfer call raised, or ``None`` when it raised nothing.
        account_number: The number of the account the transfer was made on.

    Returns:
        ``True`` when ``error`` is a 2xx ``UnexpectedResponseError`` whose body is an object
        whose ``account`` URL or ``account_id`` names an account other than ``account_number``,
        by the library's own rule for a transfer's reply.
    """
    if not (
        isinstance(error, UnexpectedResponseError)
        and error.status is not None
        and httpx2.codes.is_success(error.status)
    ):
        return False
    body: object = error.body
    if not isinstance(body, dict):
        return False
    return _names_another_bank_account(cast("dict[str, JSONValue]", body), account_number)


def transfer_error(exc: Exception, window: Armed | None, account: GateAccount) -> StepEnd:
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
            return StepEnd(outcome, reason_line(exc, account))
        case FailedSend.NOT_SENT:
            return StepEnd(skipped(f"{TRANSFER_NOT_SENT}, {error_kind(exc)}"))
        case FailedSend.NOT_SENT_AFTER_EARLIER | FailedSend.POSSIBLY_SENT:
            # A bank transfer sends one request, so nothing went out before the failed one.
            words = f"unconfirmed, {error_kind(exc)}; {CHECK_HISTORY}"
            return StepEnd(Outcome(words, Ran.UNCONFIRMED), reason_line(exc, account))


def not_sent(failed: NotSent, account: GateAccount) -> StepEnd:
    """Give how a bank transfer ended that gave no answer: declined, or by :func:`transfer_error`."""
    if failed.error is None:
        return StepEnd(DECLINED)
    return transfer_error(failed.error, failed.window, account)


def transfer_link(client: Client) -> str | TransferSkip:
    """Read the bank links and give the one a bank transfer goes through.

    Returns:
        The ``url`` of the one usable link (:func:`usable_link`); otherwise why the transfer is
        skipped: :data:`LINKS_NOT_READ` or :data:`NO_SINGLE_LINK`.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    links = attempt(client.get_linked_bank_accounts, lambda _exc: None)
    if links is None:
        return TransferSkip(LINKS_NOT_READ)
    link = usable_link(links)
    if link is None or link.url is None:
        return TransferSkip(NO_SINGLE_LINK)
    return link.url


@dataclass(frozen=True)
class BankDefault:
    """The default account a bank transfer moves money in, when it isn't the gate account.

    Attributes:
        account: The default account, in the shape the transfer steps take: its number masked
            as ``{id}`` on its screens, the gate account's by its label.
        label: Its listing label, ``A<n>``, which the confirmation screen shows.
    """

    account: GateAccount
    label: str


def default_account(accounts: Sequence[Account]) -> Account | None:
    """Pick the default as the library's ``default_entry`` does: the only listed, or the one marked.

    The library refuses a bank transfer naming any other account, so the gate predicts its
    refusal by the same rule; a test runs the same listings through both.

    Args:
        accounts: The login's accounts, in ``get_all_accounts()``'s order.

    Returns:
        The default account, or ``None`` when the listing gives no single default.
    """
    if len(accounts) == 1:
        return accounts[0]
    marked = [listed for listed in accounts if listed.is_default is True]
    if len(marked) != 1:
        return None
    return marked[0]


def bank_default(
    accounts: Sequence[Account], gate_number: str
) -> BankDefault | TransferSkip | None:
    """Give the account the bank transfers move money in, by the library's default rule.

    Args:
        accounts: The login's accounts, in ``get_all_accounts()``'s order.
        gate_number: The gate account's number.

    Returns:
        ``None`` when the gate account is the default, so the transfers go on it; the default
        account and its label when another account is; why no transfer can go on the default
        otherwise: :data:`NO_SINGLE_DEFAULT` or :data:`NO_DEFAULT_NUMBER`.
    """
    found = default_account(accounts)
    if found is None:
        return TransferSkip(NO_SINGLE_DEFAULT)
    number = found.account_number
    if not number:
        return TransferSkip(NO_DEFAULT_NUMBER)
    if number == gate_number:
        return None
    labels = listing_labels(accounts)
    others = {listed: label for listed, label in labels.items() if listed != number}
    return BankDefault(GateAccount(number, found.type or "", others), labels[number])


class TransferMethod(Protocol):
    """A bank transfer method of ``Client``, as a :class:`TransferCall` shows and makes it."""

    @property
    def __name__(self) -> str:
        """The method's name, which the screen shows."""
        ...

    def __call__(
        self, ach_relationship: str, amount: Decimal | str | int, *, account_number: str | None
    ) -> BankTransfer | None:
        """Send the transfer."""
        ...


@dataclass(frozen=True)
class TransferCall:
    """A bank transfer call, which a refusal check both shows and makes, from the same values.

    Attributes:
        send: The ``Client`` method, bound to the run's client; the screen shows its name.
        amount: The amount in dollars.
    """

    send: TransferMethod
    amount: Decimal

    def shown(self, link: str) -> str:
        """The screen's line for the call through ``link``, the account number as ``{id}``."""
        return f"call: {self.send.__name__}({link}, {self.amount}, account_number={ACCOUNT_MASK})"

    def make(self, link: str, account_number: str) -> BankTransfer | None:
        """Make the call through ``link`` with ``account_number``."""
        return self.send(link, self.amount, account_number=account_number)


def refusal_check(step: Step, context: TransferContext, call: TransferCall) -> StepEnd:
    """Check that the library refuses a transfer naming a gate account other than the default.

    The screen shows the call, the account number as ``{id}``, and asks for approval as an
    order's does; the call then runs with the gate refusing every request but a read, so
    nothing is sent even if the library tried to. Nothing can move, so no money is marked as
    possibly moved.

    Args:
        step: The transfer's row of the step table.
        context: The run's collaborators; its gate account isn't the default.
        call: The transfer call, shown on the screen and made with the gate account's number.

    Returns:
        :data:`RAISED_BEFORE_SENDING` only when the call raises the library's refusal of an
        account other than the default; ``declined`` on any answer but approval; a skip
        without a usable link, or :data:`NO_SINGLE_DEFAULT` when the library finds no single
        default, since that doesn't exercise the rule. Any other error gives its ``rejected``
        line and stops the run on its kind, and a return stops it with
        :data:`NOT_DEFAULT_ANSWERED`.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    link = transfer_link(context.client)
    if isinstance(link, TransferSkip):
        return StepEnd(skipped(link.reason))
    account, gate = context.account, context.gate
    context.check_terminal()
    if not gate.ask(note_screen([call.shown(link), NO_REQUEST_NOTE], account.screen(step.name))):
        return StepEnd(DECLINED)
    try:
        with gate.refusing():
            call.make(link, account.number)
    except FullLoginRequiredError:
        raise
    except DefaultAccountError:
        return StepEnd(skipped(NO_SINGLE_DEFAULT))
    except Exception as exc:
        if type(exc) is ValueError and exc.args == (NOT_DEFAULT_MESSAGE,):
            return StepEnd(Outcome(RAISED_BEFORE_SENDING))
        return StepEnd(
            Outcome(rejected(exc), Ran.UNANSWERED),
            reason_line(exc, account),
            then=Stops(error_kind(exc)),
        )
    return StepEnd(Outcome(ANSWERED, Ran.UNANSWERED), then=Stops(NOT_DEFAULT_ANSWERED))
