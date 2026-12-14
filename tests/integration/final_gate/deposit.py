"""The final gate's $1 deposit: one $1 deposit into the default account, sent once and never again.

The library accepts only the default account for a bank deposit. With a gate account other than
the default, the step checks that the library refuses a deposit naming it (:func:`check_deposit`,
``bank_link.refusal_check``), and the transfer section then sends the $1 on the default account,
on a row of its own, through :func:`run_deposit`.

The final gate allows one $1 deposit, made with ``account_number``, through the linked bank
account when exactly one is usable, behind the same approval screen and typed approval as every
order. The gate is armed with its resend refused, so a request that got a 401, timed out or got
no readable answer is never sent again: the transfer may have been made. Such a deposit is
``unconfirmed``. Robinhood's refusal, a 4xx other than a 408 or 409 (``refusals.is_refusal``), is
``rejected``, which doesn't show where the money would have gone; a 408 or 409 may answer a
deposit Robinhood took, so it is ``unconfirmed``. Neither counts as run, so a pass leaves the
passing tag in place. A record naming another account stops the run, as the withdrawal's
read-back does, since Robinhood recorded the deposit against an account the library accepted as
the default, and no further money step should be offered. The library refuses such a reply with
``UnexpectedResponseError``, the reply as its ``body``: that deposit is ``unconfirmed`` and stops
the run the same way. No value of the record reaches a step
line: an outcome holds only fixed words, an error's class and its HTTP status.
"""

import dataclasses
from decimal import Decimal
from typing import Final, cast

import httpx2

from greenrobin_stocks import BankTransfer, UnexpectedResponseError
from greenrobin_stocks._models.base import build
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
    skipped,
)
from tests.integration.final_gate.sending import NotSent
from tests.integration.final_gate.step_end import StepEnd, Stops
from tests.integration.final_gate.steps import Step
from tests.integration.final_gate.transfer_result import (
    TransferContext,
    TransferSkip,
    send_transfer,
)

DEPOSIT_AMOUNT: Final = Decimal(1)
"""The deposit's amount in dollars, which the library sends as ``amount=1``."""
DEPOSITED_ELSEWHERE: Final = "deposited into another account"
"""The stop's cause when a deposit's record names an account other than the one it was made on."""


def deposit_outcome(record: BankTransfer | None, account_number: str) -> str:
    """Word what the deposit's record shows of the account it went into.

    Args:
        record: The record Robinhood sent back, or ``None`` when it sent none.
        account_number: The number of the account the deposit was made on.

    Returns:
        :data:`ACCOUNT_MATCHES` when the record's ``account_id`` is ``account_number``,
        :data:`ACCOUNT_NOT_SHOWN` when it is absent or null,
        :data:`ACCOUNT_DIFFERS` for any other value, and :data:`NO_RECORD` without a
        record. The value itself is never part of the outcome.
    """
    if record is None:
        return NO_RECORD
    shown = record.raw.get("account_id")
    if shown is None:
        return ACCOUNT_NOT_SHOWN
    return ACCOUNT_MATCHES if shown == account_number else ACCOUNT_DIFFERS


def run_deposit(step: Step, context: TransferContext) -> StepEnd:
    """Deposit $1 into the default account once, behind its approval screen.

    Args:
        step: The deposit's row of the step table, or the default account's own row.
        context: The run's collaborators; its account is the default, the account the money
            goes into.

    Returns:
        How the step ended, skipped with nothing sent without a single usable link. A record
        naming another account, returned or refused by the library, stops the run with
        :data:`DEPOSITED_ELSEWHERE`. The deposit method is called at most once, whatever
        happens to it.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    client, account = context.client, context.account

    def refused_outcome(error: Exception | None) -> str | None:
        # The library refuses a 2xx reply naming another account; its body is the record the
        # deposit would have returned, judged by the record's own rule and its account URL.
        if not (
            isinstance(error, UnexpectedResponseError)
            and error.status is not None
            and httpx2.codes.is_success(error.status)
        ):
            return None
        body: object = error.body
        if not isinstance(body, dict):
            return None
        reply = cast("dict[str, object]", body)
        named = account_number_in(reply.get("account"))
        if named is not None and named != account.number:
            return ACCOUNT_DIFFERS
        shown = build(BankTransfer, {"account_id": reply.get("account_id")})
        return deposit_outcome(shown, account.number)

    link = transfer_link(client)
    if isinstance(link, TransferSkip):
        return StepEnd(skipped(link.reason))
    record = send_transfer(
        context,
        account.screen(step.name, notes=(ROUTING_NOTE,)),
        lambda: client.deposit_funds_to_robinhood_account(
            link, DEPOSIT_AMOUNT, account_number=account.number
        ),
    )
    if isinstance(record, NotSent):
        words = refused_outcome(record.error)
        ended = not_sent(record, account)
    else:
        words = deposit_outcome(record, account.number)
        ended = StepEnd(sent(words))
    if words == ACCOUNT_DIFFERS:
        return dataclasses.replace(ended, then=Stops(DEPOSITED_ELSEWHERE))
    return ended


def check_deposit(step: Step, context: TransferContext) -> StepEnd:
    """Check that the library refuses a deposit into a gate account other than the default.

    Args:
        step: The deposit's row of the step table.
        context: The run's collaborators; its gate account isn't the default.

    Returns:
        ``bank_link.refusal_check``'s result.

    Raises:
        FullLoginRequiredError: The session can't be renewed; the run stops on it.
    """
    client = context.client
    call = TransferCall(client.deposit_funds_to_robinhood_account, DEPOSIT_AMOUNT)
    return refusal_check(step, context, call)
