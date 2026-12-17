"""A refreshed pair's issue time, and a sharer whose refresh is refused while another call waits.

A refresh's new pair is stamped with the clock read when Robinhood's answer arrives, not when
the grant was sent, so a call that started while another sharer's refresh was out keeps the
pair that refresh brings. The second half guards the failing side of that overlap: a sharer's
refused refresh leaves the session file as it was, so the waiting call sends one refresh of the
file's pair. Every client runs on one ``FakeClock``; the token endpoint is
``tests.sessions.cross_process``'s, and every token is synthetic.
"""

import asyncio
import json
import threading
from pathlib import Path
from typing import cast

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, FullLoginRequiredError
from greenrobin_stocks._sessions import codec, wire
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.state import SessionState
from tests.harness import FakeClock, build_client
from tests.sessions import support
from tests.sessions.cross_process import HOLD_SECONDS, WAIT_SECONDS, TokenEndpoint, rotated_pair
from tests.sessions.refresh_support import observe_renew
from tests.sessions.renewal_support import bound_clients
from tests.sessions.sharing_support import Running, close_sync

pytestmark = pytest.mark.unit

LIFETIME = 3600
# How long Robinhood takes to answer a refresh, and how far the clock moves between one
# sharer's send and the other's call, in seconds.
ROUND_TRIP = 7
LATER = 5


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def clock() -> FakeClock:
    """The one clock every client of a case runs on."""
    return FakeClock()


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


@pytest.fixture(autouse=True)
def _session(session_file: Path, clock: FakeClock) -> None:
    """The shared file: the endpoint's initial pair, issued now for ``LIFETIME``."""
    support.write_session_file(
        session_file, support.saved_record(issued_at=clock.now(), expires_in=LIFETIME)
    )


def refresh_token_of(request: httpx2.Request) -> object:
    """The refresh token a refresh grant carries; ``None`` for any other request."""
    if request.method != "POST" or str(request.url) != wire.TOKEN_URL:
        return None
    body: object = json.loads(request.content)
    fields = cast("dict[str, object]", body) if isinstance(body, dict) else {}
    return fields.get("refresh_token")


def file_record(session_file: Path) -> SessionRecord:
    record = codec.decode(session_file.read_bytes())
    assert record is not None
    return record


def current_record(client: Client | AsyncClient) -> SessionRecord:
    session = client._state.get(SessionState).current
    assert session is not None
    return session.record


# The pair is stamped when the answer arrives


class SlowEndpoint:
    """Answers through a ``TokenEndpoint``, the clock moving on while a refresh is out.

    Attributes:
        sent_at: The clock when each refresh grant reached the endpoint.
        answered_at: The clock when each refresh grant's answer left it.
    """

    def __init__(self, clock: FakeClock) -> None:
        self.endpoint = TokenEndpoint()
        self.clock = clock
        self.sent_at: list[float] = []
        self.answered_at: list[float] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if refresh_token_of(request) is None:
            return self.endpoint.handle(request)
        self.sent_at.append(self.clock.now())
        self.clock.sleep(ROUND_TRIP)
        response = self.endpoint.handle(request)
        self.answered_at.append(self.clock.now())
        return response


@pytest.fixture(params=["Client", "AsyncClient"])
def client_of(
    request: pytest.FixtureRequest, session_dir: Path
) -> type[Client] | type[AsyncClient]:
    sync_cls, async_cls = bound_clients(session_path=session_dir)
    return sync_cls if request.param == "Client" else async_cls


def test_a_refreshed_pair_is_stamped_when_the_answer_arrives(
    client_of: type[Client] | type[AsyncClient], session_file: Path, clock: FakeClock
) -> None:
    # GIVEN a client logged in from the file, whose refresh takes a round trip to answer
    slow = SlowEndpoint(clock)
    client = build_client(client_of, handler=slow.handle, logged_in=False, clock=clock)
    try:
        support.call(client, "login")

        # WHEN it refreshes
        assert support.call(client, "refresh_token") is None

        # THEN the new pair, in memory and in the file, carries the time the answer arrived
        assert len(slow.answered_at) == 1
        answered_at = slow.answered_at[0]
        assert answered_at == slow.sent_at[0] + ROUND_TRIP
        held, saved = current_record(client), file_record(session_file)
        assert (held.access_token, held.refresh_token) == rotated_pair(1)
        assert (saved.access_token, saved.refresh_token) == rotated_pair(1)
        assert held.issued_at == saved.issued_at == answered_at
    finally:
        http = client._state.http
        if isinstance(http, httpx2.Client):
            http.close()
        else:
            asyncio.run(http.aclose())


# A sharer's refresh refused after the waiting call started


class RefusingFirstRefresh:
    """Holds the first refresh grant until ``release`` is set, then refuses it with 400.

    The refusal is the gate's own, so the endpoint never sees that grant and still accepts
    the refresh token the file holds. Every other request goes to the endpoint.

    Attributes:
        entered: Set once the first refresh has reached the gate.
        release: Set by the test to have the held refresh refused.
        timed_out: Whether the held refresh gave up waiting for ``release``.
        refresh_tokens: The refresh token of each refresh grant, in order of arrival.
        file_pairs: The session file's pair as each refresh grant after the first arrived.
    """

    def __init__(self, endpoint: TokenEndpoint, session_file: Path) -> None:
        self.endpoint = endpoint
        self.session_file = session_file
        self.entered = threading.Event()
        self.release = threading.Event()
        self.timed_out = False
        self.refresh_tokens: list[object] = []
        self.file_pairs: list[tuple[str | None, str | None]] = []
        self._guard = threading.Lock()

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        token = refresh_token_of(request)
        if token is None:
            return self.endpoint.handle(request)
        with self._guard:
            first = not self.refresh_tokens
            self.refresh_tokens.append(token)
        if not first:
            saved = file_record(self.session_file)
            self.file_pairs.append((saved.access_token, saved.refresh_token))
            return self.endpoint.handle(request)
        self.entered.set()
        self.timed_out |= not self.release.wait(HOLD_SECONDS)
        return httpx2.Response(400, json={"error": "invalid_grant"})


def test_a_sharer_refused_while_the_call_waited_leaves_one_refresh_of_the_files_pair(
    session_dir: Path, session_file: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN A inside its refresh, holding the session file, and B's call started later
    endpoint = TokenEndpoint()
    gate = RefusingFirstRefresh(endpoint, session_file)
    cls = bound_clients(session_path=session_dir)[0]
    first, second = (
        build_client(cls, handler=gate.handle, logged_in=False, clock=clock) for _ in range(2)
    )
    first.login()
    second.login()
    entries = observe_renew(monkeypatch, second._state)
    try:
        renewing = Running(first.refresh_token)
        assert gate.entered.wait(WAIT_SECONDS)
        clock.sleep(LATER)
        waiting = Running(second.refresh_token)
        assert entries.entered.wait(WAIT_SECONDS)
        assert waiting.alive()

        # WHEN A's refresh is refused
        gate.release.set()
        outcomes = [renewing.join(), waiting.join()]

        # THEN A raises, the file still held the original pair when B sent its one refresh,
        # of that pair, and B ends holding the pair it brought, as the file does
        counts = endpoint.counts()
        assert isinstance(outcomes[0], FullLoginRequiredError)
        assert outcomes[1] is None
        assert not gate.timed_out
        assert gate.refresh_tokens == [support.PLANTED_REFRESH_TOKEN] * 2
        assert gate.file_pairs == [(support.PLANTED_ACCESS_TOKEN, support.PLANTED_REFRESH_TOKEN)]
        assert (counts.refreshes, counts.refused) == (1, 0)
        held, saved = current_record(second), file_record(session_file)
        assert (held.access_token, held.refresh_token) == rotated_pair(1)
        assert (saved.access_token, saved.refresh_token) == rotated_pair(1)
    finally:
        close_sync(first, second)
