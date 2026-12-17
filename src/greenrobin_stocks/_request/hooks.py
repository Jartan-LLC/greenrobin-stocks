"""The session hook: what the request path calls before each request, and once on a 401.

The session side implements ``SessionHook`` and installs it for one client with
``install_session_hook``; until then each client holds ``NO_SESSION_HOOK``, which the
request path treats as no hook. Requests the hook sends itself pass ``hooked=False``, so it
never re-enters itself.
"""

from typing import Final, Protocol

import httpx2

from greenrobin_stocks._core import ClientState, Routine


class SessionHook(Protocol):
    """The calls the request path makes for a hooked request, each a routine."""

    def before_request(self, state: ClientState) -> Routine[None]:
        """Run before each send of a request: the first, each retry and the resend.

        Args:
            state: The state of the client whose request it is.
        """
        ...

    def after_unauthorized(self, state: ClientState, request: httpx2.Request) -> Routine[None]:
        """Run once when a request is answered 401; the request is then sent once more.

        Raising instead means the request is not sent again: the exception propagates.

        Args:
            state: The state of the client whose request it is.
            request: The request that was answered 401, as built, before any redirect hop,
                so it carries the ``Authorization`` it was sent with.
        """
        ...


class NoSessionHook:
    """The default hook, held while no login is in place: the request path treats it as no hook.

    Neither call is made for it, and a 401 is final: the request is not sent again. Its
    calls do nothing.
    """

    def before_request(
        self,
        state: ClientState,  # noqa: ARG002 -- the protocol's parameter
    ) -> Routine[None]:
        """Do nothing."""
        yield from ()

    def after_unauthorized(
        self,
        state: ClientState,  # noqa: ARG002 -- the protocol's parameter
        request: httpx2.Request,  # noqa: ARG002 -- the protocol's parameter
    ) -> Routine[None]:
        """Do nothing."""
        yield from ()


NO_SESSION_HOOK: Final[SessionHook] = NoSessionHook()
