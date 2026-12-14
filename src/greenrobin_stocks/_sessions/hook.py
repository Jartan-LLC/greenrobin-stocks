"""The session hook a login installs on the request path."""

import httpx2

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._sessions import renewal


class SessionHookImpl:
    """The session hook a login installs: each call is the renewal module's of the same name."""

    def before_request(self, state: ClientState) -> Routine[None]:
        """Run before each send of a hooked request."""
        return renewal.before_request(state)

    def after_unauthorized(self, state: ClientState, request: httpx2.Request) -> Routine[None]:
        """Run once when a hooked request is answered 401."""
        return renewal.after_unauthorized(state, request)
