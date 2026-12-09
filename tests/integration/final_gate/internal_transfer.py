"""The final gate's $1 internal transfer: one $1 move from the gate account to a second account.

The second account is the one :func:`second_account` chooses. Screens never show its number:
they name it by its listing label (``output.listing_labels``).

``transfer_funds_between_accounts`` sends reads, then two POSTs with the same body; the gate
asks about each POST on its own screen and refuses any resend. Which line the step gives
depends on how far the window got and what the call raised: a 4xx refusal other than a 408
or 409 is a line whose question stays open, any other failure before the first approval sends
nothing, and so does a POST the library's error shows never reached Robinhood (after pre_create,
``not sent after pre_create``, also the line when the library stopped on pre_create's answer
before sending create). Any other failure after the first approval leaves the transfer
possibly made (``unconfirmed``). A line names an error as :func:`error_with_body_keys` does.
After create, the transfer's record is read back by its id; :func:`_read_back` gives which
reads answer the step, fail it or stop the run.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from greenrobin_stocks import (
    Account,
    Client,
    FullLoginRequiredError,
    UnexpectedResponseError,
    UnifiedTransfer,
    UnreadableFieldError,
)
from greenrobin_stocks._core.clock import Clock
from tests.integration.final_gate.attempt import attempt
from tests.integration.final_gate.gate import Armed, window_approved
from tests.integration.final_gate.output import (
    DECLINED,
    GateAccount,
    Outcome,
    Ran,
    error_with_body_keys,
    listing_labels,
    reason_line,
    skipped,
)
from tests.integration.final_gate.sending import NotSent
from tests.integration.final_gate.steps import POLL_SECONDS, Step
from tests.integration.final_gate.transfer_result import (
    CHECK_HISTORY,
    TRANSFER_NOT_SENT,
    FailedSend,
    GoesOn,
    NeedsFullLogin,
    Stops,
    TransferContext,
    Transferred,
    TransferSkip,
    failed_send,
    send_transfer,
)

INDIVIDUAL: Final = "individual"
DEFAULT_WHY: Final = "the listing's default"
"""Why the second account is the one it is, which a screen gives after its label."""
GATE_NOT_INDIVIDUAL: Final = "the gate account isn't individual"
"""Why no account receives the transfer when the gate account, its sender, isn't listed as
``individual``: the library refuses such a sender before any request."""
NO_SINGLE_DEFAULT: Final = "no single default account"
"""Why no account receives the transfer when the listing has no single default with a number.

``run.NO_GATE_DEFAULT`` is the same words for the gate account, a stop rather than a skip."""
DEFAULT_IS_GATE: Final = "the default account is the gate account"
DEFAULT_NOT_INDIVIDUAL: Final = "the default account isn't individual"
DEFAULT_DEACTIVATED: Final = "the default account is deactivated"
NOT_GATE_TO_SECOND: Final = (
    "the transfer's record doesn't name the gate account as sender "
    "and the second account as receiver"
)
"""The stop's cause when the record read back doesn't name the two accounts sent, in their roles:
another account, the two the wrong way round, or no account at all."""

AMOUNT: Final = Decimal(1)
NOT_ONE_DOLLAR: Final = "the transfer's record doesn't show the $1 sent"
"""The stop's cause when the record read back gives another amount, or none."""
HISTORY_UNREADABLE: Final = "the transfer history holds a value the library can't read"
"""The stop's cause when the history read after the transfer raises ``UnreadableFieldError``: the
transfer's own record may be the one, so its amount and accounts aren't shown."""
COMPLETED: Final = "completed"
"""The one record state that shows the transfer was made."""
PENDING: Final = "pending"
READ_BACK_SECONDS: Final = 60
"""How long a ``pending`` record is read again before the step words what it found."""
DECLINED_AFTER_PRE_CREATE: Final = Outcome("declined after pre_create", Ran.DECLINED)
PRE_CREATE_PATH: Final = "transfer/pre_create/"
"""How the URL of the transfer's first POST ends, as the library's error guide names it."""
NOT_SENT_AFTER_PRE_CREATE: Final = "not sent after pre_create"
"""The line's words when create never reached Robinhood after pre_create went out."""


@dataclass(frozen=True)
class SecondAccount:
    """The account the internal transfer sends to.

    Attributes:
        number: Its account number, sent but never shown.
        label: Its listing label, ``A<n>``.
    """

    number: str
    label: str

    @property
    def described(self) -> str:
        """The account as a screen names it: ``<label> (<DEFAULT_WHY>)``."""
        return f"{self.label} ({DEFAULT_WHY})"


def second_account(accounts: Sequence[Account], gate_number: str) -> SecondAccount | TransferSkip:
    """Choose the account the internal transfer sends to: the login's default account.

    Only the default may receive it: the listing marks it ``is_default``, the login's own choice,
    so the tool never picks a destination itself, and the screens show it by its listing label,
    never its number.

    Args:
        accounts: The login's accounts, in ``get_all_accounts()``'s order.
        gate_number: The gate account's number.

    Returns:
        The listing's one default account when the gate account is listed as ``individual`` and
        the default isn't the gate account, is ``individual`` and isn't deactivated; else why
        not, as a skip: :data:`GATE_NOT_INDIVIDUAL` (an unlisted gate account too),
        :data:`NO_SINGLE_DEFAULT`, :data:`DEFAULT_IS_GATE`, :data:`DEFAULT_NOT_INDIVIDUAL` or
        :data:`DEFAULT_DEACTIVATED`.
    """
    gate = next((account for account in accounts if account.account_number == gate_number), None)
    if gate is None or gate.brokerage_account_type != INDIVIDUAL:
        return TransferSkip(GATE_NOT_INDIVIDUAL)
    defaults = [account for account in accounts if account.is_default is True]
    default = defaults[0] if len(defaults) == 1 else None
    number = None if default is None else default.account_number
    if default is None or not number:
        return TransferSkip(NO_SINGLE_DEFAULT)
    if number == gate_number:
        return TransferSkip(DEFAULT_IS_GATE)
    if default.brokerage_account_type != INDIVIDUAL:
        return TransferSkip(DEFAULT_NOT_INDIVIDUAL)
    if default.deactivated is True:
        return TransferSkip(DEFAULT_DEACTIVATED)
    return SecondAccount(number, listing_labels(accounts)[number])


def run_internal_transfer(
    step: Step, context: TransferContext, *, to: SecondAccount | TransferSkip
) -> Transferred:
    """Run the internal transfer step: $1 to the second account, then its record read back.

    Args:
        step: The internal transfer's row of the step table.
        context: The run's collaborators; its gate account is the account the $1 leaves.
        to: The account the $1 goes to, as :func:`second_account` chose it, or why no account
            receives it.

    Returns:
        How the step ended. The transfer method is called at most once, whatever happens.

    Raises:
        FullLoginRequiredError: The session can't be renewed before create is answered; the
            run stops on it. Once create is answered, the step's ``then`` is
            :class:`NeedsFullLogin` instead, so its line says the $1 was sent.
    """
    client, account = context.client, context.account
    if isinstance(to, TransferSkip):
        return Transferred(skipped(to.reason))
    short = context.cash_short(AMOUNT)
    if short is not None:
        return Transferred(skipped(short))
    made = send_transfer(
        context,
        account.screen(step.name, notes=(f"to: {to.described}",)),
        lambda: client.transfer_funds_between_accounts(
            AMOUNT, from_account_number=account.number, to_account_number=to.number
        ),
        approvals=2,
    )
    if isinstance(made, NotSent):
        if made.error is not None:
            return _failed(made.error, made.window, account)
        return Transferred(DECLINED_AFTER_PRE_CREATE if window_approved(made.window) else DECLINED)
    try:
        return _read_back(
            client,
            str(made.transfer_id),
            sender=account.number,
            receiver=to.number,
            clock=context.clock,
        )
    except FullLoginRequiredError as exc:
        return Transferred(_unproven(_not_read_back(exc)), then=NeedsFullLogin(exc))


def failed_transfer(exc: Exception, window: Armed | None) -> FailedSend:
    """Classify the transfer call's failure: ``failed_send``'s rule, and pre_create's answer.

    Args:
        exc: What the transfer call raised.
        window: The approval window it ran in, or ``None`` when the step raised before it.

    Returns:
        ``failed_send``'s class, except :attr:`FailedSend.NOT_SENT_AFTER_EARLIER` where that
        says possibly sent but the library stopped on pre_create's answer: its error guide says
        an ``UnexpectedResponseError`` whose ``url`` ends :data:`PRE_CREATE_PATH` and that
        carries no note was raised before create was sent. A note says the transfer may have
        been made.
    """
    kind = failed_send(exc, window)
    stopped = (
        isinstance(exc, UnexpectedResponseError)
        and exc.url.endswith(PRE_CREATE_PATH)
        and not getattr(exc, "__notes__", None)
    )
    return (
        FailedSend.NOT_SENT_AFTER_EARLIER if kind is FailedSend.POSSIBLY_SENT and stopped else kind
    )


def _failed(exc: Exception, window: Armed | None, account: GateAccount) -> Transferred:
    """How the step ended when the transfer call raised ``exc`` in or after ``window``."""
    named = error_with_body_keys(exc)
    match failed_transfer(exc, window):
        case FailedSend.REFUSED:
            outcome = Outcome(f"rejected, {named}", Ran.UNANSWERED)
            return Transferred(outcome, reason_line(exc, account))
        case FailedSend.NOT_SENT:
            return Transferred(skipped(f"{TRANSFER_NOT_SENT}, {named}"))
        case FailedSend.NOT_SENT_AFTER_EARLIER:
            # pre_create went out and leaves no record; the request that moves the money didn't.
            return Transferred(Outcome(f"{NOT_SENT_AFTER_PRE_CREATE}, {named}", Ran.SKIPPED))
        case FailedSend.POSSIBLY_SENT:
            return Transferred(Outcome(f"unconfirmed, {named}; {CHECK_HISTORY}", Ran.UNCONFIRMED))


def _read_back(
    client: Client, transfer_id: str, *, sender: str, receiver: str, clock: Clock
) -> Transferred:
    """Read the transfer's record back by its id, again while it is ``pending``.

    Each read is checked in this order, the first that holds deciding: a history not read
    (a stop when the library can't read a value, a failure otherwise), no record with the id
    (a failure), a record not naming ``sender`` then ``receiver`` (a stop), then an amount other
    than $1 (a stop); so a record wrong in both accounts and amount reads ``accounts differ``.
    A record that passes is read again while ``pending``, for up to :data:`READ_BACK_SECONDS`;
    only ``completed`` answers the step.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the caller words the step's line.
    """
    deadline = clock.now() + READ_BACK_SECONDS
    while True:
        records = attempt(client.get_unified_transfers, _history_not_read)
        if isinstance(records, Transferred):
            return records
        record = _with_id(records, transfer_id)
        if record is None:
            return Transferred(
                _unproven(f"sent, no record; {CHECK_HISTORY}"), then=GoesOn.FAILS_RUN
            )
        mismatch = _mismatch(record, sender=sender, receiver=receiver)
        if mismatch is not None:
            return mismatch
        if record.state != PENDING or clock.now() >= deadline:
            words = f"sent, read back, state {record.state or 'none'}"
            if record.state == COMPLETED:
                return Transferred(Outcome(words))
            return Transferred(_unproven(f"{words}; {CHECK_HISTORY}"))
        clock.sleep(POLL_SECONDS)


def _history_not_read(exc: Exception) -> Transferred:
    """How the step ends when the history read after the transfer raised ``exc``."""
    unreadable = isinstance(exc, UnreadableFieldError)
    then = Stops(HISTORY_UNREADABLE) if unreadable else GoesOn.FAILS_RUN
    return Transferred(_unproven(_not_read_back(exc)), then=then)


def _unproven(words: str) -> Outcome:
    """The step's outcome once the transfer was sent but its record didn't show it as sent."""
    return Outcome(words, Ran.UNCONFIRMED)


def _not_read_back(exc: Exception) -> str:
    """The step's words when the history read after the transfer raised ``exc``."""
    return f"sent, not read back, {error_with_body_keys(exc)}; {CHECK_HISTORY}"


def _mismatch(record: UnifiedTransfer, *, sender: str, receiver: str) -> Transferred | None:
    """How the step ends on a record that doesn't show the $1 sent; ``None`` when it does."""
    if record.originating_account_id != sender or record.receiving_account_id != receiver:
        return Transferred(
            _unproven(f"sent, accounts differ; {CHECK_HISTORY}"), then=Stops(NOT_GATE_TO_SECOND)
        )
    # The record's currency isn't checked: no read has recorded the value an internal
    # transfer's record carries there, and a wrong guess would stop a live run after the money
    # moved.
    if record.amount != AMOUNT:
        return Transferred(
            _unproven(f"sent, amount differs; {CHECK_HISTORY}"), then=Stops(NOT_ONE_DOLLAR)
        )
    return None


def _with_id(records: Sequence[UnifiedTransfer], transfer_id: str) -> UnifiedTransfer | None:
    """The first record whose id is ``transfer_id``, compared exactly, as the account ids are."""
    return next((record for record in records if record.id == transfer_id), None)
