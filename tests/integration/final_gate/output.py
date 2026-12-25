"""Everything the final-gate tool prints: step lines, the approval screen and the reason line.

A step line holds a step's name and its outcome in the live suite's report terms: kinds, exception
class names and HTTP statuses, the library's fixed detail of two error types, and the key names,
never the values, of an ``UnexpectedResponseError``'s JSON object body. The approval screen and the
reason line are the only places a request or Robinhood's message appears, and both mask every
account number the login's listing holds: the gate account's as ``{id}``, any other by its listing
label, such as ``{A2}``, so a screen names the account a request sends to.
Nothing here reads a request's headers, or an exception's own message beyond that detail: the part
an ``UnexpectedResponseError`` adds after its URL and status, and an ``UnreadableFieldError``'s
message. Neither holds a body, header or query value; two of those details carry a word from the
answer, a page link's host origin and a login challenge's kind, neither of them account data.

An outcome of a step that didn't run is an :class:`Outcome` whose ``ran`` says why, so the run
reads whether a step ran from that field and never from the words.
"""

import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, cast

import httpx2

from greenrobin_stocks import (
    Account,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import REPORT_ANSWER
from greenrobin_stocks._models.base import Model
from tests.integration.report import NO_STATUS, held_fields, status_text

SCREEN_OPEN: Final = "----- approval screen -----"
SCREEN_CLOSE: Final = "----- end of approval screen -----"
REASON_PREFIX: Final = "reason: "
NO_REASON_TEXT: Final = "no reason text"
ACCOUNT_MASK: Final = "{id}"


class Ran(enum.Enum):
    """Whether a step ran, as the run's closing checks and the passing tag read it."""

    YES = "yes"
    """It sent its request or made its read; a step that asks Robinhood a question got an
    answer that settles it."""
    SKIPPED = "skipped"
    """It sent nothing for want of what it needs, or the day-trade count held it."""
    DECLINED = "declined"
    """The owner declined it at its approval screen."""
    RULED_OUT = "ruled out"
    """The account's kind rules it out: an account takes one crypto path or the other."""
    UNCONFIRMED = "unconfirmed"
    """Its transfer may have been made, but no answer of Robinhood's showed it made as sent: to
    or from the gate account, and for the internal transfer to the second account, for $1, and
    completed."""
    UNANSWERED = "unanswered"
    """It sent a request, and Robinhood's answer leaves the step's question open."""


@dataclass(frozen=True)
class Outcome:
    """A step's outcome: the words its step line shows, and whether the step ran.

    Attributes:
        words: What the step line says after the step's name.
        ran: Whether the step ran.
    """

    words: str
    ran: Ran = Ran.YES


RESTED: Final = "rested, cancel confirmed"
FILLED: Final = "filled"
HELD: Final = Outcome("held", Ran.SKIPPED)
PARKED: Final = Outcome("parked", Ran.RULED_OUT)
DECLINED: Final = Outcome("declined", Ran.DECLINED)
NOT_SENT: Final = "not sent, interrupted before its approval"
RAISED_BEFORE_SENDING: Final = "raised before sending"
"""A check's answer when the library refused the call before building any request."""

APPROVAL_PROMPT: Final = "type approve to send it; anything else declines it"
CANCEL_NOTE: Final = "it is cancelled at once after it rests"
HOLD_NOTE: Final = "it is held for {} seconds after it rests, then cancelled"
"""A held order's note, its hold in seconds filled in: a spread is read through its hold first."""
NO_REQUEST_NOTE: Final = "the library is expected to raise before sending: it builds no request"
CANCEL_REPLY_PREFIX: Final = "cancel reply of "

_SEPARATOR: Final = "; "


@dataclass(frozen=True)
class GateAccount:
    """The gate account as every approval screen, reason line and the confirmation screen show it.

    Attributes:
        number: Its account number, which they mask as ``{id}``.
        type: Its type, ``cash`` or ``margin``, which the screens show.
        others: The listing's other account numbers, each mapped to its listing label, ``A<n>``,
            and the official API account's number, once read, mapped to ``API``; they show each
            as its label in braces, such as ``{A2}``.
    """

    number: str
    type: str
    others: Mapping[str, str]

    def screen(self, step: str, notes: tuple[str, ...] = ()) -> "Screen":
        """Give the approval screen of a step that places no order: no cost, nothing to cancel."""
        return Screen(step, self, None, Ending.NO_CANCEL, notes=notes)


class Ending(enum.Enum):
    """How a screen's order ends when neither a hold nor a later step decides it."""

    AT_ONCE = "at once"
    """It is cancelled at once after it rests."""
    NO_CANCEL = "no cancel"
    """The step doesn't cancel it: it fills, completes or is no order."""


@dataclass(frozen=True)
class CancelledBy:
    """The order is left resting until a later step, ``step``, cancels it."""

    step: str


@dataclass(frozen=True)
class HeldFor:
    """The order is held ``seconds`` after it rests, then cancelled: a spread's hold."""

    seconds: int


OrderEnding = Ending | CancelledBy | HeldFor
"""How a screen's order ends: one of them, so no screen can give it two ways."""


def listing_labels(accounts: Sequence[Account]) -> Mapping[str, str]:
    """Label each listed account number ``A<n>``, by its place in the listing from ``A0``.

    Args:
        accounts: The login's accounts, in ``get_all_accounts()``'s order.

    Returns:
        Each account number that is set, mapped to its label.
    """
    return {
        account.account_number: f"A{index}"
        for index, account in enumerate(accounts)
        if account.account_number
    }


@dataclass(frozen=True)
class Screen:
    """What the approval screen shows beside the request: the step and the gate account.

    Attributes:
        step: The step's name, as its step line names it.
        account: The gate account, whose type the screen shows and whose number, and the
            listing's other numbers, it masks.
        most_cost: The most the buy can cost, or ``None`` for a sell.
        ending: How the order ends after it rests.
        notes: Lines shown after the request and its body, holding no account value, such
            as where a transfer goes by its listing label.
    """

    step: str
    account: GateAccount
    most_cost: Decimal | None
    ending: OrderEnding
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class OrderCall:
    """A ``Client`` order method's name and arguments, shown in place of a request.

    The no-crypto-account check shows it, because that call builds no request.
    """

    method: str
    pair: str
    quantity: Decimal
    limit_price: Decimal


def mask_account(text: str, account: GateAccount) -> str:
    """Show the gate account's number as ``{id}`` and each other listed number by its label.

    Args:
        text: The text to mask.
        account: The gate account, with the listing's other numbers.

    Returns:
        ``text`` with every occurrence of the gate account's number replaced by ``{id}``, then of
        each other number by its label in braces, such as ``{A2}``, nothing else changed; an empty
        number masks nothing.
    """
    number = account.number
    masked = text.replace(number, ACCOUNT_MASK) if number else text
    for other, label in account.others.items():
        if other:
            masked = masked.replace(other, f"{{{label}}}")
    return masked


def step_line(name: str, outcome: str | Outcome) -> str:
    """Word a step's line.

    Args:
        name: The step's name.
        outcome: The step's outcome, one of this module's outcome words or builders.

    Returns:
        ``<name>: <outcome's words>``.
    """
    words = outcome.words if isinstance(outcome, Outcome) else outcome
    return f"{name}: {words}"


def skipped(reason: str) -> Outcome:
    """Give the outcome of a step the tool skipped.

    Args:
        reason: Why, by kind, such as ``settled cash short``.

    Returns:
        ``skipped, <reason>``, a step that didn't run.
    """
    return Outcome(f"skipped, {reason}", Ran.SKIPPED)


def rejected(exc: BaseException) -> str:
    """Word the outcome of an order call that raised, as :func:`error_kind` names the error.

    Args:
        exc: What the call raised.

    Returns:
        ``rejected, <error_kind's words>``.
    """
    return f"rejected, {error_kind(exc)}"


def failed(exc: BaseException) -> str:
    """Word the outcome of a read-only step whose read raised, as :func:`error_kind` names it.

    Args:
        exc: What the read raised.

    Returns:
        ``failed, <error_kind's words>``.
    """
    return f"failed, {error_kind(exc)}"


def error_kind(exc: BaseException) -> str:
    """Name an error by its class and HTTP status, and the library's fixed detail when it has one.

    Args:
        exc: The error.

    Returns:
        ``<class name>, status <n>`` when ``exc.status`` is an ``int`` (not a ``bool``),
        else ``<class name>, no status``; then ``, <detail>`` for an
        ``UnexpectedResponseError`` whose message ends with a detail after its URL and status,
        and for an ``UnreadableFieldError``, whose message names the model, the field's path
        and the kind of value expected; either without the report clause both messages end with.
    """
    status = status_text(exc)
    kind = f"{type(exc).__name__}, {NO_STATUS if status is None else f'status {status}'}"
    detail = _fixed_detail(exc)
    return kind if detail is None else f"{kind}, {detail}"


def _fixed_detail(exc: BaseException) -> str | None:
    message = exc.args[0] if exc.args and isinstance(exc.args[0], str) else ""
    message = message.removesuffix(f"; {REPORT_ANSWER}")
    if isinstance(exc, UnreadableFieldError):
        return message or None
    if not isinstance(exc, UnexpectedResponseError):
        return None
    # The message is "<phrase>: <METHOD> <redacted URL>[, status <n>][: <detail>]"; the head is
    # rebuilt from the attributes, so the URL is never parsed.
    head = f"{exc.method} {exc.url}" + ("" if exc.status is None else f", status {exc.status}")
    _, found, detail = message.partition(f"{head}: ")
    return detail if found and detail else None


def body_keys(body: object) -> str | None:
    """Name the keys of a JSON object body, never a value.

    Args:
        body: An answer's body, as a request error holds it.

    Returns:
        ``body keys <names>`` for a mapping, its keys in order joined by commas (``none`` for
        an empty one); ``None`` for any other body.
    """
    if not isinstance(body, Mapping):
        return None
    keys = cast("Mapping[object, object]", body)
    return f"body keys {', '.join(str(key) for key in keys) or 'none'}"


def error_with_body_keys(exc: BaseException) -> str:
    """Name an error by its class, its status and its JSON object body's keys.

    The internal transfer's step line names an error so. Unlike :func:`error_kind`, it gives no
    status for an error without one and no detail, and names an ``UnexpectedResponseError``'s
    JSON object body by its keys (:func:`body_keys`).

    Args:
        exc: The error.

    Returns:
        ``<class name>[, status <n>][, body keys <names>]``.
    """
    status = status_text(exc)
    keys = body_keys(exc.body) if isinstance(exc, UnexpectedResponseError) else None
    return ", ".join(
        part
        for part in (type(exc).__name__, None if status is None else f"status {status}", keys)
        if part is not None
    )


def reply_shape(reply: object) -> str:
    """Name what a reply holds by its shape, never by a value.

    Args:
        reply: What a library call returned.

    Returns:
        ``none`` for ``None``; for a model, its class name and the fields it declares that
        hold a value, ``<class>, fields <names>`` (``fields none`` when none does); for
        anything else, its type name.
    """
    if reply is None:
        return "none"
    if isinstance(reply, Model):
        return f"{type(reply).__name__}, fields {', '.join(held_fields(reply)) or 'none'}"
    return type(reply).__name__


def cancel_reply_line(name: str, reply: object) -> str:
    """Word the line recording what a step's cancel answered, by its shape.

    Args:
        name: The step's name.
        reply: What the cancel call returned.

    Returns:
        ``cancel reply of <name>: <shape>``, the shape as :func:`reply_shape` words it.
    """
    return f"{CANCEL_REPLY_PREFIX}{name}: {reply_shape(reply)}"


def reason_text(body: object) -> str:
    """Read Robinhood's reason from a refusal's body, on one line.

    Args:
        body: The refusal's body: decoded JSON, text, or ``""`` when empty.

    Returns:
        For a mapping, ``<key>: <text>`` for each key whose value is text or a list of
        text, in the body's order; for a list, its text items; for text, itself. Parts
        and a key's items are joined by a semicolon and a space, and line breaks become
        spaces. ``no reason text`` when the body holds no text.
    """
    if isinstance(body, Mapping):
        parts = [
            f"{key}: {text}"
            for key, value in cast("Mapping[object, object]", body).items()
            if (text := _text_of(value))
        ]
        found = _SEPARATOR.join(parts)
    else:
        found = _text_of(body)
    return " ".join(found.splitlines()) if found else NO_REASON_TEXT


def _text_of(value: object) -> str:
    if isinstance(value, str):
        return value if value.strip() else ""
    if isinstance(value, list):
        items = cast("list[object]", value)
        return _SEPARATOR.join(item for item in items if isinstance(item, str) and item.strip())
    return ""


def reason_line(exc: BaseException, account: GateAccount) -> str | None:
    """Give the reason line that follows a rejection's step line, when Robinhood answered.

    Args:
        exc: What the order call raised.
        account: The gate account, its number masked as ``{id}`` and the listing's other
            numbers by their labels, such as ``{A2}``.

    Returns:
        ``reason: <reason text>`` for a ``RequestRefusedError``, read from its body and
        never from its message; ``None`` for anything else.
    """
    if not isinstance(exc, RequestRefusedError):
        return None
    return REASON_PREFIX + mask_account(reason_text(exc.body), account)


def rejection_lines(name: str, exc: BaseException, account: GateAccount) -> list[str]:
    """Give a rejected step's line, and its reason line when Robinhood answered.

    Args:
        name: The step's name.
        exc: What the order call raised.
        account: The gate account, masked as ``reason_line`` masks it.

    Returns:
        The step's ``rejected`` line, then ``reason_line``'s line when it gives one.
    """
    reason = reason_line(exc, account)
    return [step_line(name, rejected(exc)), *([reason] if reason else [])]


def request_screen(request: httpx2.Request, screen: Screen) -> list[str]:
    """Build the approval screen for an order request, as it will be sent.

    Args:
        request: The request the gate holds; its headers are never shown.
        screen: The step and the gate account.

    Returns:
        The screen's lines, opening and closing with the fixed lines: the method, the URL
        and the body as sent, with the gate account's number as ``{id}`` and each other
        listed number by its label, such as ``{A2}``.
    """
    masked_url = mask_account(str(request.url), screen.account)
    masked_body = mask_account(request.content.decode("utf-8"), screen.account)
    return _screen_lines(
        screen, [f"request: {request.method} {masked_url}", f"body: {masked_body}", *screen.notes]
    )


def call_screen(call: OrderCall, screen: Screen) -> list[str]:
    """Build the no-crypto-account check's approval screen, for a call that builds no request.

    Returns:
        The screen's lines, opening and closing with the fixed lines.
    """
    shown = (
        f"call: {call.method}({call.pair}, quantity {call.quantity:f}, "
        f"limit price {call.limit_price:f})"
    )
    return _screen_lines(screen, [shown, NO_REQUEST_NOTE])


def note_screen(shown: Sequence[str], screen: Screen) -> list[str]:
    """Build the approval screen for a step the gate shows no request of, from its own lines.

    Args:
        shown: What the step will do, one line each, holding no account value.
        screen: The step and the gate account.

    Returns:
        The screen's lines, opening and closing with the fixed lines.
    """
    return _screen_lines(screen, list(shown))


def _screen_lines(screen: Screen, shown: list[str]) -> list[str]:
    lines = [SCREEN_OPEN, f"step: {screen.step}", f"account type: {screen.account.type}", *shown]
    if screen.most_cost is not None:
        lines.append(f"most it can cost: {screen.most_cost:f}")
    match screen.ending:
        case Ending.AT_ONCE:
            lines.append(CANCEL_NOTE)
        case HeldFor(seconds):
            lines.append(HOLD_NOTE.format(seconds))
        case CancelledBy(step):
            lines.append(f"it rests until the {step} step cancels it")
        case Ending.NO_CANCEL:
            pass
    return [*lines, APPROVAL_PROMPT, SCREEN_CLOSE]


def stop_lines(
    step: str,
    cause: str,
    *,
    still_open: Sequence[str],
    unfinished: Sequence[str],
    moved: Sequence[str],
) -> list[str]:
    """Word a stop: where and why, then what is left, by step name only.

    When the stop is an order or cancel failure, the run has already printed that step's
    step line and, when Robinhood answered, its reason line; these lines follow them.

    Args:
        step: The step that stopped the run.
        cause: An exception class name and status, or the unexpected state's kind.
        still_open: The steps whose orders may still be open.
        unfinished: The round trips whose bought quantity isn't sold.
        moved: The transfer steps approved but stopped before their step line.

    Returns:
        ``stopped at <step>: <cause>``, then the closing lines.
    """
    return [f"stopped at {step}: {cause}", *closing_lines(still_open, unfinished, moved=moved)]


def closing_lines(
    still_open: Sequence[str], unfinished: Sequence[str], *, moved: Sequence[str]
) -> list[str]:
    """List what a run leaves for the owner to unwind or check, by step name only.

    Args:
        still_open: The steps whose orders may still be open.
        unfinished: The round trips whose bought quantity isn't sold.
        moved: The transfer steps approved but stopped before their step line, whose transfer
            may have been sent.

    Returns:
        ``still open: <steps>``, ``money may have moved: <steps>`` and ``round trip unfinished:
        <steps>``, each only when it has a step.
    """
    lines: list[str] = []
    if still_open:
        lines.append(f"still open: {', '.join(still_open)}")
    if moved:
        lines.append(f"money may have moved: {', '.join(moved)}")
    if unfinished:
        lines.append(f"round trip unfinished: {', '.join(unfinished)}")
    return lines
