"""Test helpers for the public refresh call: a refresh gate and a renew-entry observer.

``RefreshGate`` sits in front of a ``TokenEndpoint`` and holds the first refresh it is sent
until the test releases it, so a test knows one sharer is inside its refresh, holding the
session file's locks, before it starts another. ``observe_renew`` reports when a given
client's ``refresh_token()`` enters ``renew``. Both bound every wait, so a deadlock fails the
case instead of hanging the suite.

The module holds definitions only: pytest imports it under ``--doctest-modules``.
"""

import asyncio
import threading

import httpx2
import pytest

import greenrobin_stocks._sessions.refresh as refresh_module
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._sessions import renewal, wire
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.state import RenewalOutcome, Trigger
from tests.sessions.cross_process import HOLD_SECONDS, TokenEndpoint


class RefreshGate:
    """Holds the first refresh grant sent to ``endpoint`` until ``release`` is set.

    Attributes:
        entered: Set once the first refresh has reached the gate.
        release: Set by the test to let the held refresh go on to the endpoint.
        timed_out: Whether the held refresh gave up waiting for ``release``.
    """

    def __init__(self, endpoint: TokenEndpoint) -> None:
        """Hold nothing yet; answer every request through ``endpoint``."""
        self.endpoint = endpoint
        self.entered = threading.Event()
        self.release = threading.Event()
        self.timed_out = False
        self._guard = threading.Lock()
        self._claimed = False

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        """A ``Client``'s handler: the first refresh waits for ``release``, blocking."""
        if self._claim(request):
            self.entered.set()
            self.timed_out |= not self.release.wait(HOLD_SECONDS)
        return self.endpoint.handle(request)

    async def handle_async(self, request: httpx2.Request) -> httpx2.Response:
        """An ``AsyncClient``'s handler: the first refresh waits off the event loop."""
        if self._claim(request):
            self.entered.set()
            released = await asyncio.to_thread(self.release.wait, HOLD_SECONDS)
            self.timed_out |= not released
        return await self.endpoint.handle_async(request)

    def _claim(self, request: httpx2.Request) -> bool:
        """Whether ``request`` is the first refresh the gate sees; only the token URL counts."""
        if request.method != "POST" or str(request.url) != wire.TOKEN_URL:
            return False
        with self._guard:
            first, self._claimed = not self._claimed, True
        return first


class RenewEntries:
    """The ``renew`` calls one client's ``refresh_token()`` made, and an event on the first.

    Attributes:
        entered: Set when the observed client first enters ``renew``.
        count: The ``renew`` calls the observed client made.
    """

    def __init__(self) -> None:
        """Nothing observed yet."""
        self.entered = threading.Event()
        self.count = 0


def observe_renew(monkeypatch: pytest.MonkeyPatch, state: ClientState) -> RenewEntries:
    """Wrap ``renew`` to record each call the client of ``state`` makes for the refresh call."""
    entries = RenewEntries()
    renew = renewal.renew

    def observed(
        state_: ClientState, stale: SessionRecord, trigger: Trigger
    ) -> Routine[RenewalOutcome]:
        if state_ is state and trigger == refresh_module.TRIGGER:
            entries.count += 1
            entries.entered.set()
        return (yield from renew(state_, stale, trigger))

    monkeypatch.setattr(renewal, "renew", observed)
    return entries


def arrive_on_refresh(monkeypatch: pytest.MonkeyPatch, endpoint: TokenEndpoint) -> None:
    """Make every ``renew`` the refresh call starts call ``endpoint.arrive`` as it begins."""
    renew = renewal.renew

    def arriving(
        state: ClientState, stale: SessionRecord, trigger: Trigger
    ) -> Routine[RenewalOutcome]:
        if trigger == refresh_module.TRIGGER:
            endpoint.arrive()
        return (yield from renew(state, stale, trigger))

    monkeypatch.setattr(renewal, "renew", arriving)
