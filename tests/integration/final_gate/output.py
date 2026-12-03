"""Everything the final-gate tool prints: step lines, the approval screen and the reason line.

A step line holds a step's name and its outcome in the live suite's report terms: kinds, exception
class names and HTTP statuses, the library's fixed detail of two error types, and the key names,
never the values, of an ``UnexpectedResponseError``'s JSON object body. The approval screen and the
reason line are the only places a request or Robinhood's message appears, and both mask every
account number the login's listing holds: the gate account's as ``{id}``, any other as ``{other}``.
Nothing here reads a request's headers, or an exception's own message beyond that detail: the part
an ``UnexpectedResponseError`` adds after its URL and status, and an ``UnreadableFieldError``'s
message. Neither holds a body, header or query value; two of those details carry a word from the
answer, a page link's host origin and a login challenge's kind, neither of them account data.

An outcome of a step that didn't run is an :class:`Outcome` whose ``ran`` says why, so the run
reads whether a step ran from that field and never from the words.
"""

import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final, cast

import httpx2

from greenrobin_stocks import RequestRefusedError, UnexpectedResponseError, UnreadableFieldError
from greenrobin_stocks._models.base import Model
from tests.integration.report import NO_STATUS, held_fields, status_text

SCREEN_OPEN: Final = "----- approval screen -----"
SCREEN_CLOSE: Final = "----- end of approval screen -----"
REASON_PREFIX: Final = "reason: "
NO_REASON_TEXT: Final = "no reason text"
ACCOUNT_MASK: Final = "{id}"
OTHER_ACCOUNT_MASK: Final = "{other}"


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
    """Its transfer may have been made, but no answer of Robinhood's showed that it was, or,
    for the internal transfer, that it completed."""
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

APPROVAL_PROMPT: Final = "type approve to send it; anything else declines it"
CANCEL_NOTE: Final = "it is cancelled at once after it rests"
HOLD_NOTE: Final = "it is held for {} seconds after it rests, then cancelled"
"""A held order's note, its hold in seconds filled in: a spread is read through its hold first."""
NO_REQUEST_NOTE: Final = "the library is expected to raise before sending: it builds no request"
CANCEL_REPLY_PREFIX: Final = "cancel reply of "

_SEPARATOR: Final = "; "


@dataclass(frozen=True)
class Screen:
    """What the approval screen shows beside the request: the step and the gate account.

    Attributes:
        step: The step's name, as its step line names it.
        account_type: The gate account's type, ``cash`` or ``margin``.
        account_number: The gate account's number, which the screen masks as ``{id}``.
        most_cost: The most the buy can cost, or ``None`` for a sell.
        cancel_at_once: Whether the order is cancelled at once after it rests.
        cancelled_by: The name of the later step that cancels the order, for one left resting;
            ``None`` otherwise.
        others: The listing's other account numbers, which the screen masks as ``{other}``.
        held_seconds: How long the order is held after it rests before its cancel, for a
            spread; ``None`` otherwise.
        notes: Lines shown after the request and its body, holding no account value, such
            as where a transfer goes by its listing label.
    """

    step: str
    account_type: str
    account_number: str
    most_cost: Decimal | None
    cancel_at_once: bool
    cancelled_by: str | None = None
    others: tuple[str, ...] = field(kw_only=True)
    held_seconds: int | None = None
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Refuse a screen that gives its order more than one way to end.

        Raises:
            ValueError: If ``cancel_at_once`` is true and ``cancelled_by`` names a step, or
                ``held_seconds`` is set with either.
        """
        if self.cancel_at_once and self.cancelled_by is not None:
            raise ValueError("a screen's order is cancelled at once or by a later step, not both")
        if self.held_seconds is not None and (self.cancel_at_once or self.cancelled_by is not None):
            raise ValueError("a held order is cancelled after its hold, not at once or later")


@dataclass(frozen=True)
class GateAccount:
    """The gate account as the transfer steps and the refresh check show it.

    Attributes:
        number: Its account number, which their screens and reason lines mask as ``{id}``.
        type: Its type, ``cash`` or ``margin``, which their screens show.
        others: The listing's other account numbers, which their screens and reason lines mask
            as ``{other}``.
    """

    number: str
    type: str
    others: tuple[str, ...]

    def screen(self, step: str, notes: tuple[str, ...] = ()) -> Screen:
        """Give the approval screen of a step that places no order: no cost, nothing to cancel."""
        return Screen(
            step,
            self.type,
            self.number,
            None,
            cancel_at_once=False,
            others=self.others,
            notes=notes,
        )


@dataclass(frozen=True)
class OrderCall:
    """A ``Client`` order method's name and arguments, shown in place of a request.

    The no-crypto-account check shows it, because that call builds no request.
    """

    method: str
    pair: str
    quantity: Decimal
    limit_price: Decimal


def mask_account(text: str, account_number: str, others: Sequence[str]) -> str:
    """Show the gate account's number as ``{id}`` and each other listed number as ``{other}``.

    Args:
        text: The text to mask.
        account_number: The gate account's number.
        others: The listing's other account numbers.

    Returns:
        ``text`` with every occurrence of the gate account's number replaced by ``{id}``,
        then of each other number by ``{other}``, nothing else changed; an empty number
        masks nothing.
    """
    masked = text.replace(account_number, ACCOUNT_MASK) if account_number else text
    for other in others:
        if other:
            masked = masked.replace(other, OTHER_ACCOUNT_MASK)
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


def unconfirmed(exc: BaseException) -> Outcome:
    """Give the outcome of a transfer whose call raised without Robinhood's refusal.

    Args:
        exc: What the transfer call raised.

    Returns:
        ``unconfirmed, <error_kind's words>``, a step not proven to have run.
    """
    return Outcome(f"unconfirmed, {error_kind(exc)}", Ran.UNCONFIRMED)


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
        and the kind of value expected.
    """
    status = status_text(exc)
    kind = f"{type(exc).__name__}, {NO_STATUS if status is None else f'status {status}'}"
    detail = _fixed_detail(exc)
    return kind if detail is None else f"{kind}, {detail}"


def _fixed_detail(exc: BaseException) -> str | None:
    message = exc.args[0] if exc.args and isinstance(exc.args[0], str) else ""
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


def reason_line(exc: BaseException, account_number: str, others: Sequence[str]) -> str | None:
    """Give the reason line that follows a rejection's step line, when Robinhood answered.

    Args:
        exc: What the order call raised.
        account_number: The gate account's number, masked as ``{id}``.
        others: The listing's other account numbers, masked as ``{other}``.

    Returns:
        ``reason: <reason text>`` for a ``RequestRefusedError``, read from its body and
        never from its message; ``None`` for anything else.
    """
    if not isinstance(exc, RequestRefusedError):
        return None
    return REASON_PREFIX + mask_account(reason_text(exc.body), account_number, others)


def rejection_lines(
    name: str, exc: BaseException, account_number: str, others: Sequence[str]
) -> list[str]:
    """Give a rejected step's line, and its reason line when Robinhood answered.

    Args:
        name: The step's name.
        exc: What the order call raised.
        account_number: The gate account's number, masked as ``{id}``.
        others: The listing's other account numbers, masked as ``{other}``.

    Returns:
        The step's ``rejected`` line, then ``reason_line``'s line when it gives one.
    """
    reason = reason_line(exc, account_number, others)
    return [step_line(name, rejected(exc)), *([reason] if reason else [])]


def request_screen(request: httpx2.Request, screen: Screen) -> list[str]:
    """Build the approval screen for an order request, as it will be sent.

    Args:
        request: The request the gate holds; its headers are never shown.
        screen: The step and the gate account.

    Returns:
        The screen's lines, opening and closing with the fixed lines: the method, the URL
        and the body as sent, with the gate account's number as ``{id}`` and each other
        listed number as ``{other}``.
    """
    masked_url = mask_account(str(request.url), screen.account_number, screen.others)
    masked_body = mask_account(
        request.content.decode("utf-8"), screen.account_number, screen.others
    )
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
    lines = [SCREEN_OPEN, f"step: {screen.step}", f"account type: {screen.account_type}", *shown]
    if screen.most_cost is not None:
        lines.append(f"most it can cost: {screen.most_cost:f}")
    if screen.cancel_at_once:
        lines.append(CANCEL_NOTE)
    if screen.held_seconds is not None:
        lines.append(HOLD_NOTE.format(screen.held_seconds))
    if screen.cancelled_by is not None:
        lines.append(f"it rests until the {screen.cancelled_by} step cancels it")
    return [*lines, APPROVAL_PROMPT, SCREEN_CLOSE]


def stop_lines(
    step: str,
    cause: str,
    *,
    still_open: Sequence[str],
    unfinished: Sequence[str],
) -> list[str]:
    """Word a stop: where and why, then what is left, by step name only.

    When the stop is an order or cancel failure, the run has already printed that step's
    step line and, when Robinhood answered, its reason line; these lines follow them.

    Args:
        step: The step that stopped the run.
        cause: An exception class name and status, or the unexpected state's kind.
        still_open: The steps whose orders may still be open.
        unfinished: The round trips whose bought quantity isn't sold.

    Returns:
        ``stopped at <step>: <cause>``, then the closing lines.
    """
    return [f"stopped at {step}: {cause}", *closing_lines(still_open, unfinished)]


def closing_lines(still_open: Sequence[str], unfinished: Sequence[str]) -> list[str]:
    """List what a run leaves for the owner to unwind, by step name only.

    Args:
        still_open: The steps whose orders may still be open.
        unfinished: The round trips whose bought quantity isn't sold.

    Returns:
        ``still open: <steps>`` and ``round trip unfinished: <steps>``, each only when it
        has a step.
    """
    lines: list[str] = []
    if still_open:
        lines.append(f"still open: {', '.join(still_open)}")
    if unfinished:
        lines.append(f"round trip unfinished: {', '.join(unfinished)}")
    return lines
