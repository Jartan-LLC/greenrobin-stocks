"""The public refresh call's routine: renew the session once, however many share its file.

``refresh_session`` is the body of both clients' ``refresh_token``. It leaves every check to
``renew`` and adds the issue-time rule: the call returns holding a pair issued no earlier than
its own start, a pair's issue time being when the answer that brought it arrived. ``renew``'s
first call either refreshes, issuing a pair now, or adopts the pair another sharer saved in the
file. An adopted pair issued before the call started, or of unknown age, is renewed once more;
one issued since was renewed while this call waited, so it is kept. A call thus sends at most
one refresh on a clock that doesn't step back.

The routine reads the current session and the clock without a lock, as the session hook does;
``renew`` takes the locks.
"""

from typing import Final

from greenrobin_stocks._core import ClientState, LoginRequiredError, Routine
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.renewal import renew_then_again
from greenrobin_stocks._sessions.state import SessionState, Trigger

TRIGGER: Final = Trigger.REFRESH_TOKEN
_LOGGED_OUT_MESSAGE: Final[str] = (
    "a logout ended this client's login during refresh_token: call login() first"
)


def refresh_session(state: ClientState) -> Routine[None]:
    """Renew the client's session once, keeping a pair another sharer renewed meanwhile.

    It raises what ``renew`` raises; ``renew``'s ``Raises:`` section is the list.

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
