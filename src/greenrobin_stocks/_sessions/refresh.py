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
does; ``renew`` takes the locks, sends the refresh and saves.
"""

from typing import Final

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._sessions.errors import FULL_LOGIN_MESSAGE, FullLoginRequiredError
from greenrobin_stocks._sessions.renewal import renew
from greenrobin_stocks._sessions.state import SessionState

TRIGGER: Final = "refresh_token"


def refresh_session(state: ClientState) -> Routine[None]:
    """Renew the client's session once, keeping a pair another sharer renewed meanwhile.

    Args:
        state: The client's state.

    Raises:
        FullLoginRequiredError: The client holds no session, or it can't be renewed.
        SessionUsernameMismatchError: The session file holds a pair not recorded for the
            session's username; nothing was sent, nothing changed.
        RetryLaterError: Robinhood answered the refresh 429 or 503; nothing changed.
        RequestFailedError: The refresh's connection was never made, so nothing was sent;
            nothing changed.
        OSError: With ``store_session`` on, the session file, its lock file or their directory
            can't be read, created or locked; nothing was sent, nothing changed.
    """
    sessions = state.get(SessionState)
    started = state.clock.now()
    first = sessions.current
    if first is None:
        raise FullLoginRequiredError(FULL_LOGIN_MESSAGE)
    yield from renew(state, first.record, TRIGGER)
    after = sessions.current
    # A concurrent logout cleared the session during the renewal: no pair is left to renew.
    if after is None:
        raise FullLoginRequiredError(FULL_LOGIN_MESSAGE)
    issued_at = after.record.issued_at
    if issued_at is not None and issued_at >= started:
        return
    yield from renew(state, after.record, TRIGGER)
