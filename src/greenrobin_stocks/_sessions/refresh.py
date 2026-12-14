"""The public refresh call's routine: renew the session once, however many share its file.

``refresh_session`` is the body of both clients' ``refresh_token``. It leaves every check to
``renew`` and adds one rule around it, the issue-time rule: the call returns holding a pair
issued no earlier than its own start. ``renew``'s first call either refreshes, which issues
a pair now, or adopts the pair another sharer saved in the file. An adopted pair issued
before the call started, or of unknown age, was saved before this call was made, so it is
renewed once more, from that pair; one issued since was renewed while this call waited, so
it is kept. A call thus sends at most one refresh on a clock that doesn't step back, and
calls ``renew`` at most twice.

The routine reads the current session and the clock without a lock, as the session hook
does; ``renew`` takes the locks, sends the refresh and saves, and ``renew_then_again`` applies
the issue-time rule to the session the first renewal leaves.
"""

from typing import Final

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._sessions.errors import FullLoginRequiredError
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.renewal import renew_then_again
from greenrobin_stocks._sessions.state import SessionState, Trigger

TRIGGER: Final = Trigger.REFRESH_TOKEN


def refresh_session(state: ClientState) -> Routine[None]:
    """Renew the client's session once, keeping a pair another sharer renewed meanwhile.

    It raises what ``renew`` raises; ``renew``'s ``Raises:`` section is the list. Its own
    case is below.

    Args:
        state: The client's state.

    Raises:
        FullLoginRequiredError: The client holds no session, at the start or once renewed,
            when a logout ended it meanwhile.
    """
    sessions = state.get(SessionState)
    started = state.clock.now()
    first = sessions.current
    if first is None:
        raise FullLoginRequiredError()

    def issued_before_the_start(record: SessionRecord) -> bool:
        return record.issued_at is None or record.issued_at < started

    outcome = yield from renew_then_again(state, first.record, TRIGGER, issued_before_the_start)
    # A concurrent logout cleared the session during the renewal: no pair is left to renew.
    if outcome.session is None:
        raise FullLoginRequiredError()
