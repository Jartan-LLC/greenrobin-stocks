"""The public refresh call's routine: renew the session once, however many share its file.

``refresh_session`` is the body of both clients' ``refresh_token``. It leaves every check to
``renew`` and adds one rule around it, the issue-time rule: the call returns holding a pair
issued no earlier than its own start. A pair's issue time is when the answer that brought it
arrived. ``renew``'s first call either refreshes, which issues a pair now, or adopts the pair
another sharer saved in the file. An adopted pair whose answer arrived before the call
started, or of unknown age, was issued before this call was made, so it is renewed once
more, from that pair; one whose answer arrived since was renewed while this call waited, so
it is kept. A call thus sends at most one refresh on a clock that doesn't step back, and
calls ``renew`` at most twice.

The routine reads the current session and the clock without a lock, as the session hook
does; ``renew`` takes the locks, sends the refresh and saves, and ``renew_then_again`` applies
the issue-time rule to the session the first renewal leaves.
"""

from typing import Final

from greenrobin_stocks._core import ClientState, LoginRequiredError, Routine
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.renewal import renew_then_again
from greenrobin_stocks._sessions.state import SessionState, Trigger

TRIGGER: Final = Trigger.REFRESH_TOKEN
_LOGGED_OUT_MESSAGE: Final[str] = (
    "refresh_token can only be called when logged in, and the client was logged out during the call"
)


def refresh_session(state: ClientState) -> Routine[None]:
    """Renew the client's session once, keeping a pair another sharer renewed meanwhile.

    It raises what ``renew`` raises; ``renew``'s ``Raises:`` section is the list. Its own
    case is below.

    Args:
        state: The client's state.

    Raises:
        LoginRequiredError: The client holds no session, at the start or once renewed: a
            logout ended its login during the call.
    """
    sessions = state.get(SessionState)
    started = state.clock.now()
    first = sessions.current
    if first is None:
        raise LoginRequiredError(_LOGGED_OUT_MESSAGE)

    def issued_before_the_start(record: SessionRecord) -> bool:
        return record.issued_at is None or record.issued_at < started

    outcome = yield from renew_then_again(state, first.record, TRIGGER, issued_before_the_start)
    # A concurrent logout cleared the session during the renewal: no pair is left to renew.
    if outcome.session is None:
        raise LoginRequiredError(_LOGGED_OUT_MESSAGE)
