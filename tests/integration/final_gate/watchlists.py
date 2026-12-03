"""The final gate's watchlist writes: a temporary list created, created again, renamed, deleted.

The list's name is made up for the run, :data:`LIST_NAME_PREFIX` and the run's UTC start time,
so no list of the owner's has it. Each write shows its request on the approval screen and is
sent only on the typed approval word, as an order is, with the gate's resend after a 401. From
the create's approval on, the list counts as possibly made: the create's step is listed still
open until the delete answers, and the duplicate's too once it may have made a second list.

The create records the reply's shape, and whether the list's ``owner`` is the ``user/``
profile's id, read once after it, as ``yes`` or ``no``. An empty reply makes
``create_watchlist`` raise after the list was made, so a create that raised after its request
went out counts as possibly made: the rename and the delete still run, and the delete tries
each name the list may have, the renamed one first. The duplicate's 4xx refusal is the answer
the step asks for. Once a second list may share the name, the library can't tell the two apart
(each by-name call raises before any write), so the rename and the delete are skipped and both
lists are left, by name, for the owner to delete in the app. A write that went out with no
answer the library could read is recorded by its error kind. No step line holds a value but the
made-up name.
"""

import datetime
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Generic, NoReturn, Protocol, TypeVar

from greenrobin_stocks import Client, FullLoginRequiredError, UnknownWatchlistError, Watchlist
from tests.integration.final_gate.gate import Armed, Declined, Gate
from tests.integration.final_gate.output import (
    DECLINED,
    Outcome,
    Screen,
    error_kind,
    failed,
    reply_shape,
)
from tests.integration.final_gate.safeguards import is_refusal, sent_nothing
from tests.integration.final_gate.steps import (
    WATCHLIST_CREATE,
    WATCHLIST_DELETE,
    WATCHLIST_DUPLICATE,
    WATCHLIST_RENAME,
    Step,
)

LIST_NAME_PREFIX: Final = "final gate check "
RENAMED_SUFFIX: Final = " renamed"
NOT_CREATED: Final = "no list created"
DUPLICATE_ACCEPTED: Final = "accepted, two lists share the name"
MAY_HAVE_BEEN_MADE: Final = "sent, may have been made"
NOT_FOUND: Final = "no list of the run's names found"

_T = TypeVar("_T")


class EditRun(Protocol):
    """The run's safeguards and marks, as the watchlist writes use them."""

    @property
    def account_type(self) -> str:
        """The gate account's type, which every approval screen shows."""
        ...

    @property
    def account_number(self) -> str:
        """The gate account's number, which every approval screen masks."""
        ...

    @property
    def other_numbers(self) -> tuple[str, ...]:
        """The listing's other account numbers, which every approval screen masks too."""
        ...

    def skip(self, reason: str) -> NoReturn:
        """Skip the step with ``reason``."""
        ...

    def refused(self, exc: Exception) -> NoReturn:
        """End the step on Robinhood's refusal, its answer, printed with its reason line."""
        ...

    def check_terminal(self, step: Step) -> None:
        """Stop the run at its first prompt when the owner's input isn't a terminal."""
        ...

    def mark_open(self, step: Step) -> None:
        """List ``step`` still open until :meth:`mark_closed`."""
        ...

    def mark_closed(self, step: Step) -> None:
        """Take ``step`` off the still-open list."""
        ...


@dataclass(frozen=True)
class _Wrote(Generic[_T]):
    """A write Robinhood answered, with its reply; ``None`` for an empty one."""

    reply: _T | None


@dataclass(frozen=True)
class _Failed:
    """A write that raised, with what it raised and whether its request may have gone out."""

    error: Exception
    sent: bool


class _Declined:
    """A write the owner declined: nothing was sent and nothing raised."""


class WatchlistSection:
    """Runs the watchlist rows of the step table on one made-up list."""

    def __init__(self, run: EditRun, *, client: Client, gate: Gate, now: float) -> None:
        """Write a list named for ``now`` on ``client`` through ``run``'s safeguards.

        Args:
            run: The run's safeguards and marks.
            client: The run's client, every non-GET request through ``gate``.
            gate: The approval gate.
            now: The run's start, in seconds since the epoch, which names the list.
        """
        self._run = run
        self._client = client
        self._gate = gate
        stamp = datetime.datetime.fromtimestamp(now, datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
        self._name = f"{LIST_NAME_PREFIX}{stamp}"
        self._renamed = f"{self._name}{RENAMED_SUFFIX}"
        self._names: tuple[str, ...] = ()
        """The names the list may have, the newest first; empty while no list may exist."""
        self._shared = False
        """Whether a second list may share the list's first name."""

    def runners(self) -> dict[Step, Callable[[Step], str | Outcome]]:
        """Give each watchlist row's runner, which returns the row's outcome.

        Returns:
            The create, the duplicate, the rename and the delete, by row.
        """
        return {
            WATCHLIST_CREATE: self._create,
            WATCHLIST_DUPLICATE: self._duplicate,
            WATCHLIST_RENAME: self._rename,
            WATCHLIST_DELETE: self._delete,
        }

    def _create(self, step: Step) -> str | Outcome:
        def made() -> None:
            self._names = (self._name,)
            self._run.mark_open(step)

        def undo() -> None:
            self._names = ()
            self._run.mark_closed(step)

        written = self._write(step, lambda: self._client.create_watchlist(self._name), made)
        if isinstance(written, _Declined):
            return DECLINED
        if isinstance(written, _Failed):
            return self._failure(written, undo=undo)
        owner = self._owner_matches(written.reply)
        return f"created, reply {reply_shape(written.reply)}; owner matches profile: {owner}"

    def _owner_matches(self, reply: Watchlist | None) -> str:
        """Say whether the list's ``owner`` is the profile's id: ``yes`` or ``no``, never an id."""
        try:
            profile = self._client.load_user_profile()
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            return f"not read, {error_kind(exc)}"
        owner = None if reply is None else reply.raw.get("owner")
        return "yes" if owner is not None and owner == profile.id else "no"

    def _duplicate(self, step: Step) -> str | Outcome:
        self._check_made()

        def made() -> None:
            self._shared = True
            self._run.mark_open(step)

        def undo() -> None:
            self._shared = False
            self._run.mark_closed(step)

        written = self._write(step, lambda: self._client.create_watchlist(self._name), made)
        if isinstance(written, _Declined):
            return DECLINED
        if isinstance(written, _Failed):
            return self._failure(written, undo=undo)
        return DUPLICATE_ACCEPTED

    def _rename(self, step: Step) -> str | Outcome:
        self._check_alone()
        before = self._names

        def made() -> None:
            self._names = (self._renamed, *before)

        def undo() -> None:
            self._names = before

        written = self._write(
            step, lambda: self._client.rename_watchlist(self._name, self._renamed), made
        )
        if isinstance(written, _Declined):
            return DECLINED
        if isinstance(written, _Failed):
            return self._failure(written, undo=undo)
        self._names = (self._renamed,)
        return f"renamed, reply {reply_shape(written.reply)}"

    def _delete(self, step: Step) -> str | Outcome:
        self._check_alone()
        for name in self._names:
            written = self._write(step, lambda name=name: self._client.delete_watchlist(name))
            if isinstance(written, _Declined):
                return DECLINED
            if isinstance(written, _Failed):
                if isinstance(written.error, UnknownWatchlistError) and not written.sent:
                    continue
                return self._failure(written)
            self._made_none()
            return f"deleted, reply {reply_shape(written.reply)}"
        self._made_none()
        return NOT_FOUND

    def _made_none(self) -> None:
        self._names = ()
        self._run.mark_closed(WATCHLIST_CREATE)

    def _check_made(self) -> None:
        if not self._names:
            self._run.skip(NOT_CREATED)

    def _check_alone(self) -> None:
        self._check_made()
        if self._shared:
            self._run.skip(f"two lists may share the name {self._name}; delete both in the app")

    def _write(
        self, step: Step, call: Callable[[], _T], made: Callable[[], None] | None = None
    ) -> _Wrote[_T] | _Failed | _Declined:
        self._run.check_terminal(step)
        screen = Screen(
            step.name,
            self._run.account_type,
            self._run.account_number,
            None,
            cancel_at_once=False,
            others=self._run.other_numbers,
        )
        window: Armed | None = None
        try:
            with self._gate.armed(screen, on_approve=made) as window:
                return _Wrote(call())
        except Declined:
            return _Declined()
        except FullLoginRequiredError:
            raise
        except Exception as exc:
            # Only a write the owner approved can have gone out; a by-name lookup that
            # raises comes before the gate's screen.
            approved = window is not None and window.approved is not None
            return _Failed(exc, sent=approved and not sent_nothing(exc))

    def _failure(self, failure: _Failed, *, undo: Callable[[], None] | None = None) -> str:
        """Word a failed write's outcome; a 4xx refusal ends the step by ``refused``."""
        error = failure.error
        if failure.sent:
            return f"{MAY_HAVE_BEEN_MADE}, {error_kind(error)}"
        if undo is not None:
            undo()
        if is_refusal(error):
            self._run.refused(error)
        return failed(error)
