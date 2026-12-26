"""The one cancel-all run the order areas share: the account check, the loop, the stop note.

An area reads its open orders and names them with :func:`sort_open_orders`, describes itself
with :class:`CancelAllNames` (its method, the read its note points to, its caveat and the
exceptions that stop it), and hands both to :func:`run` with its own one-order cancel. The run
refuses everything when an open order is of another account than its request named, sends
each cancel once in the order read, counts a ``RequestFailedError`` as failed and tries the
rest, and ends with ``CancelAllError`` when a cancel failed or an open order couldn't be named.
Any other ``Exception`` from a cancel stops it with :func:`_stopped_note` added.

A ``KeyboardInterrupt`` or a task cancellation mostly arrives while a cancel's request is out,
where the driver closes the routine and re-raises the same object, so the routine can't note
it: the area's method makes a :class:`CancelAllProgress`, passes it to the routine and runs the
routine inside :func:`noting_interrupt`, which adds the same note from the progress.
"""

import asyncio
import json
from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Generic, Literal, TypeVar

from greenrobin_stocks._accounts import account_of_read
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError
from greenrobin_stocks._orders.ids import is_order_id
from greenrobin_stocks._orders.increments import REPORT_BUG
from greenrobin_stocks._request import (
    CancelAllError,
    JSONValue,
    RequestFailedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request.errors import uncancelled_text

_O = TypeVar("_O")

_STOPPED = "Cancel-all stopped during a cancel, which may have been accepted."
# The history read builds closed orders too, so one it can't read fails the read the
# note points to, while running cancel-all again still works.
_HISTORY_CAVEAT = (
    "That read raises UnreadableFieldError if any order in the account's history can't be read,"
    " and running {method} again still works then."
)
_SETTLING_CAVEAT = (
    "An order whose cancel was just taken may still read open for a few seconds,"
    " so read again after a moment."
)


@dataclass(frozen=True)
class OrderOwner:
    """What the account check needs of one readable open order.

    Attributes:
        number: The account the order names; ``None`` when it names none.
        sent: The accounts the order's request named.
        body: The order's record, the refusal's ``body``.
    """

    number: str | None
    sent: tuple[str, ...]
    body: JSONValue


@dataclass(frozen=True)
class OpenOrders(Generic[_O]):
    """An area's open orders, sorted into those cancel-all can name and those it can't.

    Attributes:
        by_id: The nameable orders by id, in the order read, each id once.
        owners: Every readable open order's account, for the account check; ``()`` where the
            area has no accounts.
        listed: Every number of the account listing read; ``()`` without accounts.
        unnamed: How many open orders can't be named.
        unnamed_records: Their records, each once, in the order read.
    """

    by_id: Mapping[str, _O]
    owners: tuple[OrderOwner, ...] = ()
    listed: tuple[str, ...] = ()
    unnamed: int = 0
    unnamed_records: tuple[JSONValue, ...] = ()


def sort_open_orders(
    items: Iterable[tuple[tuple[str, ...], JSONValue]],
    *,
    build: Callable[[JSONValue], _O],
    order_id: Callable[[_O], str | None],
    account: Callable[[_O], str | None] | None = None,
    listed: Sequence[str] = (),
) -> OpenOrders[_O]:
    """Sort the open orders listed into those cancel-all can name and those it can't.

    An order is named only by an id :func:`~greenrobin_stocks._orders.ids.is_order_id` accepts,
    so every id the run sends is one path segment, whatever the area's model reads; an order
    the builder refuses, with no id, or with an id that rule refuses is unnamed. Paging over a
    history that changes during the read may list an order twice: a named order is kept once,
    since a second cancel would be refused and report a cancelled order as failed, and an
    unnamed record is kept once, judged by its JSON with sorted keys, so it is counted once.
    Membership is a key lookup, not a list scan.

    Args:
        items: The open orders only, each with the accounts its request named.
        build: Builds an order; ``UnreadableFieldError`` leaves the item unnamed.
        order_id: The id an order is read with, ``None`` when it has none.
        account: The account an order names, when the area checks accounts.
        listed: Every number of the account listing read.

    Returns:
        The sorted open orders.
    """
    by_id: dict[str, _O] = {}
    owners: list[OrderOwner] = []
    records: dict[str, JSONValue] = {}
    for sent, item in items:
        try:
            order: _O | None = build(item)
        except UnreadableFieldError:
            order = None
        name = None
        if order is not None:
            if account is not None:
                owners.append(OrderOwner(account(order), sent, item))
            name = order_id(order)
        if order is not None and name is not None and is_order_id(name):
            by_id.setdefault(name, order)
        else:
            records.setdefault(json.dumps(item, sort_keys=True, separators=(",", ":")), item)
    return OpenOrders(
        by_id=by_id,
        owners=tuple(owners),
        listed=tuple(listed),
        unnamed=len(records),
        unnamed_records=tuple(records.values()),
    )


@dataclass(frozen=True)
class CancelAllNames:
    """What an area's stop note and failures name.

    Attributes:
        method: The area's cancel-all method.
        account_number: Whether that method takes ``account_number``.
        read: The read the note points to for the orders left.
        still_open: What marks an order left in that read, ending "for the orders that ...".
        caveat: ``"history"`` when that read fails on any unreadable order in the history;
            ``"settling"`` when a just-cancelled order may read open for a few seconds.
        orders_url: The open-order read's URL, the refusal's and the unnamed failure's ``url``.
        stops: Exception kinds that stop the run, each with the sentence its note opens with.
    """

    method: str
    account_number: bool
    read: str
    still_open: str
    caveat: Literal["history", "settling"] | None
    orders_url: str
    stops: tuple[tuple[type[Exception], str], ...] = ()


def _stopped_note(  # noqa: PLR0913 -- the note's four counts, by name
    names: CancelAllNames,
    *,
    cancelled: int,
    failed: int,
    untried: int,
    uncancelled: int,
    stop: str | None = None,
) -> str:
    """Count, for an exception that stopped cancel-all during a cancel, the orders of each outcome.

    The note names no order id or account number: it is printed with the traceback, and
    exception messages keep both out, as ``CancelAllError``'s does.
    """
    same = " with the same account_number" if names.account_number else ""
    parts = [
        stop or _STOPPED,
        f"Cancelled: {cancelled}. Failed: {failed}. Not attempted: {untried}.",
        f"Run {names.method} again{same} to cancel the rest, or read {names.read}{same}"
        f" for the orders that {names.still_open}.",
    ]
    if names.caveat == "history":
        parts.append(_HISTORY_CAVEAT.format(method=names.method))
    elif names.caveat == "settling":
        parts.append(_SETTLING_CAVEAT)
    if uncancelled:
        parts.append(f"{uncancelled_text(uncancelled)}.")
    return " ".join(parts)


class CancelAllProgress:
    """One cancel-all call's progress, which its method makes and its routine updates.

    Attributes:
        cancelled: The ids whose cancel succeeded, in the order sent.
        failed: The ids whose cancel raised a ``RequestFailedError``, in the order sent.
        first_failure: The first of those exceptions.
    """

    def __init__(self) -> None:
        """Start with nothing sent."""
        self._names: CancelAllNames | None = None
        self._total = 0
        self._attempted = 0
        self._uncancelled = 0
        self._finished = False
        self.cancelled: list[str] = []
        self.failed: list[str] = []
        self.first_failure: RequestFailedError | None = None

    def start(self, names: CancelAllNames, *, total: int, uncancelled: int) -> None:
        """Record the run's names, how many cancels it will send and how many orders it can't."""
        self._names = names
        self._total = total
        self._uncancelled = uncancelled

    def attempt(self) -> None:
        """Record that the next cancel is about to be sent."""
        self._attempted += 1

    def cancelled_one(self, order_id: str) -> None:
        """Record that the cancel in flight succeeded."""
        self.cancelled.append(order_id)

    def failed_one(self, order_id: str, error: RequestFailedError) -> None:
        """Record that the cancel in flight failed, keeping the first failure."""
        self.failed.append(order_id)
        if self.first_failure is None:
            self.first_failure = error

    def finish(self) -> None:
        """Record that every cancel was tried."""
        self._finished = True

    def note(self, stop: str | None = None) -> str:
        """Return the stop note, the cancel in flight counted as neither tried nor not attempted.

        Raises:
            RuntimeError: The run hasn't started, a library defect.
        """
        if self._names is None:
            msg = f"the cancel-all run hasn't started; {REPORT_BUG}"
            raise RuntimeError(msg)
        return _stopped_note(
            self._names,
            cancelled=len(self.cancelled),
            failed=len(self.failed),
            untried=self._total - self._attempted,
            uncancelled=self._uncancelled,
            stop=stop,
        )

    def interrupt_note(self) -> str | None:
        """Return the stop note from the first send until the loop ends, else ``None``."""
        if self._attempted == 0 or self._finished:
            return None
        return self.note()


@contextmanager
def noting_interrupt(progress: CancelAllProgress) -> Generator[None, None, None]:
    """Add the stop note to a ``KeyboardInterrupt`` or task cancellation raised while the loop runs.

    The same object is raised again; any other exception passes untouched.

    Args:
        progress: The progress the routine run inside updates.

    Yields:
        Nothing; the routine runs in the ``with`` block.
    """
    try:
        yield
    except (KeyboardInterrupt, asyncio.CancelledError) as interrupt:
        note = progress.interrupt_note()
        if note is not None:
            interrupt.add_note(note)
        raise


def run(
    state: ClientState,
    open_orders: OpenOrders[_O],
    send: Callable[[ClientState, str], Routine[object]],
    names: CancelAllNames,
    progress: CancelAllProgress,
) -> Routine[list[_O]]:
    """Cancel every open order named, in the order read, each once, whatever the others do.

    Every readable open order must be of an account its request named, or nothing is sent.

    Args:
        state: The client's state.
        open_orders: The area's open orders.
        send: The area's cancel of one checked id.
        names: What the note and the failures name.
        progress: The call's progress, which its method may read after an interrupt.

    Returns:
        The open orders named, as read, when every cancel succeeded and every open order could
        be named.

    Raises:
        UnexpectedResponseError: An open order is of an account not asked for, or names none;
            ``body`` holds the order and nothing is sent.
        CancelAllError: After the last cancel, a cancel had raised a ``RequestFailedError``, or
            an open order couldn't be named; chained to the first failed cancel, or with none,
            to an ``UnexpectedResponseError`` for the open-order read whose ``body`` holds the
            records of the open orders not named.
        Exception: A stop kind, or any other exception a cancel raised, with the stop note.
    """
    for owner in open_orders.owners:
        account_of_read(
            owner.number,
            open_orders.listed,
            owner.sent,
            record="an open order",
            url=names.orders_url,
            body=owner.body,
            outcome="; no order was cancelled",
        )
    progress.start(names, total=len(open_orders.by_id), uncancelled=open_orders.unnamed)
    stops = tuple(kind for kind, _ in names.stops)
    for order_id in open_orders.by_id:
        progress.attempt()
        try:
            yield from send(state, order_id)
        except stops as error:
            error.add_note(progress.note(stop=_stop_sentence(names, error)))
            raise
        except RequestFailedError as error:
            progress.failed_one(order_id, error)
        except Exception as error:
            error.add_note(progress.note())
            raise
        else:
            progress.cancelled_one(order_id)
    progress.finish()
    failure = progress.first_failure
    if failure is None and open_orders.unnamed:
        failure = UnexpectedResponseError(
            method="GET",
            url=names.orders_url,
            body=list(open_orders.unnamed_records),
            detail="open orders with an id or record that can't be read weren't cancelled",
        )
    if failure is not None:
        raise CancelAllError(
            cancelled_ids=progress.cancelled,
            failed_ids=progress.failed,
            first_failure=failure,
            uncancelled=open_orders.unnamed,
        )
    return list(open_orders.by_id.values())


def _stop_sentence(names: CancelAllNames, error: Exception) -> str:
    return next(sentence for kind, sentence in names.stops if isinstance(error, kind))
