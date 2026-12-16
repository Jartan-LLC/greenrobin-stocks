"""A closed client refuses every request it would send, on both clients and both kinds of httpx2 client.

Each case closes a ``Client`` or an ``AsyncClient``, on its own httpx2 client (answered by the
suite mock, which the root conftest puts behind httpx2's default transports) or on a caller's
(``build_client``), then sends a GET and a POST through the request path's entries. Then one
case per edge: a request held inside the transport while the close runs on another thread, a
send step that gets past the request path's checks before the close lands, a close during the
hook's call before a send or after a 401, and a client whose stored session is stale. The last checks are the two
``close()`` docstrings' structure.
"""

import asyncio
import inspect
import logging
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._core import ClientState, Routine, blocking, run_async, run_sync
from greenrobin_stocks._core.state import sync_http
from greenrobin_stocks._request import ConnectionFailedError, attempt_with, build_request, request
from greenrobin_stocks._request.attempt import send_following
from greenrobin_stocks._request.entries import post_noting_outcome
from greenrobin_stocks._request.errors import unsent
from greenrobin_stocks._request.settings import install_session_hook
from greenrobin_stocks._sessions.state import SessionState
from greenrobin_stocks._streaming.opening import CLIENT_CLOSED
from tests.conftest import HttpMock
from tests.harness import HarnessRun, build_client
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import SAMPLE_URL, GuardedClient, refresh_answer

pytestmark = pytest.mark.unit

URL = "https://api.robinhood.com/synthetic-closed/"
HOP_URL = "https://api.robinhood.com/synthetic-hop/"
OUTCOME = "an order may have been placed"
LIMIT = 10.0


class Opened:
    """One case's client, closed or used through the event loop its kind needs."""

    def __init__(self, client: Client | AsyncClient) -> None:
        self.client = client
        self._runner = asyncio.Runner() if isinstance(client, AsyncClient) else None

    @property
    def state(self) -> ClientState:
        return self.client._state

    def run(self, routine: Routine[Any]) -> Any:
        """Run ``routine`` on the client's driver."""
        if isinstance(self.client, AsyncClient):
            assert self._runner is not None
            return self._runner.run(run_async(self.state, routine))
        return run_sync(self.state, routine)

    def close(self) -> None:
        """Close the client."""
        if isinstance(self.client, AsyncClient):
            assert self._runner is not None
            self._runner.run(self.client.close())
        else:
            self.client.close()

    def end(self) -> None:
        """Close the client and its httpx2 client, the caller's included, and the loop."""
        self.close()
        http = self.state.http
        if isinstance(http, httpx2.AsyncClient):
            assert self._runner is not None
            self._runner.run(http.aclose())
            self._runner.close()
        else:
            http.close()


@pytest.fixture(
    params=[
        pytest.param(("Client", True), id="Client-own"),
        pytest.param(("Client", False), id="Client-caller's"),
        pytest.param(("AsyncClient", True), id="AsyncClient-own"),
        pytest.param(("AsyncClient", False), id="AsyncClient-caller's"),
    ]
)
def opened(request: pytest.FixtureRequest, http: HttpMock) -> Iterator[Opened]:
    """A client of each kind on its own httpx2 client and on a caller's, ended after the case."""
    kind, own = request.param
    cls = Client if kind == "Client" else AsyncClient
    client = cls(store_session=False) if own else build_client(cls, handler=http.handle)
    case = Opened(client)
    yield case
    case.end()


def routines(state: ClientState) -> list[tuple[str, Routine[Any]]]:
    """A hooked GET, and a POST whose failure may note that Robinhood acted."""
    return [
        ("GET", request(state, "GET", URL)),
        ("POST", post_noting_outcome(state, URL, json={"synthetic": True}, outcome=OUTCOME)),
    ]


def assert_refused(error: ConnectionFailedError, method: str, *, first_send: bool) -> None:
    """The closed client's refusal: its text, no answer, nothing chained or noted."""
    assert CLIENT_CLOSED in str(error)
    assert error.method == method
    assert (error.status, error.body) == (None, None)
    assert error.__cause__ is None
    assert error.__context__ is None
    assert unsent(error) is first_send
    assert getattr(error, "__notes__", []) == []


# A GET and a POST after the close


def test_a_get_and_a_post_after_the_close_raise_connection_failed_and_send_nothing(
    opened: Opened, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    # GIVEN a client, closed, whose GET and POST the mock would answer
    http.get(URL, json={"ok": True})
    http.post(URL, json={"ok": True})
    opened.close()
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")

    for method, routine in routines(opened.state):
        # WHEN it sends
        with pytest.raises(ConnectionFailedError) as raised:
            opened.run(routine)

        # THEN the closed client's refusal, before anything reaches the transport
        assert_refused(raised.value, method, first_send=True)
    assert http.calls == []
    assert [record for record in caplog.records if record.levelno > logging.DEBUG] == []


# A request already out when the close runs


def test_a_request_held_in_the_transport_is_answered_and_the_next_is_refused():
    # GIVEN a Client on a caller's httpx2 client whose transport holds the first request
    entered, release = threading.Event(), threading.Event()
    seen: list[str] = []

    def held(sent: httpx2.Request) -> httpx2.Response:
        seen.append(sent.method)
        entered.set()
        assert release.wait(LIMIT)
        return httpx2.Response(200, json={"ok": True})

    client = build_client(Client, handler=held)
    outcome: list[object] = []
    sender = threading.Thread(
        target=lambda: outcome.append(run_sync(client._state, request(client._state, "GET", URL))),
        daemon=True,
    )
    sender.start()
    assert entered.wait(LIMIT)

    # WHEN the client closes while that request is held
    client.close()

    # THEN the close didn't wait for it; once released it is answered; the next is refused
    assert sender.is_alive()
    release.set()
    sender.join(LIMIT)
    assert not sender.is_alive()
    assert outcome == [{"ok": True}]
    with pytest.raises(ConnectionFailedError) as raised:
        run_sync(client._state, request(client._state, "GET", URL))
    assert_refused(raised.value, "GET", first_send=True)
    assert seen == ["GET"]
    sync_http(client._state).close()


# A send step past the checks when the close lands


def closing_step(opened: Opened, loop: asyncio.AbstractEventLoop | None):
    """A send step that closes the client, as another thread would, then sends."""

    def close_now() -> None:
        if loop is None:
            opened.client.close()
        else:
            client = opened.client
            assert isinstance(client, AsyncClient)
            asyncio.run_coroutine_threadsafe(client.close(), loop).result(LIMIT)

    def step(sent: httpx2.Request) -> Routine[httpx2.Response]:
        yield from blocking(close_now)
        return (yield from send_following(sent))

    return step


@pytest.mark.parametrize("kind", ["Client", "AsyncClient"])
def test_a_send_past_the_checks_on_a_closed_httpx2_client_is_refused_unsent(
    kind: str, http: HttpMock
):
    # GIVEN a client on its own httpx2 client, and a send step the close lands in
    http.get(URL, json={"ok": True})
    client = Client(store_session=False) if kind == "Client" else AsyncClient(store_session=False)
    opened = Opened(client)
    state = opened.state

    def build() -> httpx2.Request:
        return build_request(state, "GET", URL, params=None, json=None, data=None)

    async def on_its_loop() -> Any:
        step = closing_step(opened, asyncio.get_running_loop())
        assert isinstance(client, AsyncClient)
        return await run_async(
            state, attempt_with(state, "GET", URL, hooked=True, build=build, send=step)
        )

    def send() -> Any:
        if isinstance(client, AsyncClient):
            return asyncio.run(on_its_loop())
        step = closing_step(opened, None)
        return opened.run(attempt_with(state, "GET", URL, hooked=True, build=build, send=step))

    # WHEN the pass sends after the close closed the httpx2 client
    with pytest.raises(ConnectionFailedError) as raised:
        send()

    # THEN httpx2's own refusal is the closed client's, unsent: nothing was sent
    assert state.http.is_closed
    assert_refused(raised.value, "GET", first_send=True)
    assert http.calls == []


def test_a_redirect_hop_refused_by_a_closed_httpx2_client_is_not_unsent():
    # GIVEN a Client whose first send is answered with a redirect after the client and its
    # caller's httpx2 client closed
    seen: list[str] = []

    def closing_redirect(sent: httpx2.Request) -> httpx2.Response:
        seen.append(str(sent.url))
        client.close()
        sync_http(client._state).close()
        return httpx2.Response(302, headers={"Location": HOP_URL})

    client = build_client(Client, handler=closing_redirect)

    # WHEN the pass follows the redirect
    with pytest.raises(ConnectionFailedError) as raised:
        run_sync(client._state, request(client._state, "GET", URL))

    # THEN the hop is refused; the first send went out, so the failure isn't unsent
    assert_refused(raised.value, "GET", first_send=False)
    assert seen == [URL]


@pytest.mark.parametrize("own", [True, False], ids=["own", "caller's"])
def test_a_runtime_error_on_an_open_client_propagates(own: bool, http: HttpMock):
    # GIVEN an open Client whose transport raises RuntimeError
    failure = RuntimeError("synthetic transport failure")

    def failing(_: httpx2.Request) -> httpx2.Response:
        raise failure

    if own:
        http.add("GET", URL, body=failure)
        client = Client(store_session=False)
    else:
        client = build_client(Client, handler=failing)

    # WHEN it sends, THEN the RuntimeError is not taken for the closed client's refusal
    with pytest.raises(RuntimeError) as raised:
        run_sync(client._state, request(client._state, "GET", URL))
    assert raised.value is failure
    client.close()
    sync_http(client._state).close()


# A close during the hook's calls


class ClosingHook:
    """A session hook that closes the client in one of its calls, as another thread would."""

    def __init__(self, client: Client, *, on_unauthorized: bool) -> None:
        self.client = client
        self.on_unauthorized = on_unauthorized

    def before_request(self, state: ClientState) -> Routine[None]:
        if not self.on_unauthorized:
            self.client.close()
        yield from ()

    def after_unauthorized(
        self,
        state: ClientState,
        request: httpx2.Request,
    ) -> Routine[None]:
        if self.on_unauthorized:
            self.client.close()
        yield from ()


def test_a_close_during_the_hook_refuses_the_request_it_ran_for():
    # GIVEN a Client whose hook closes it before the first send
    seen: list[str] = []

    def answering(sent: httpx2.Request) -> httpx2.Response:
        seen.append(sent.method)
        return httpx2.Response(200, json={"ok": True})

    client = build_client(Client, handler=answering)
    install_session_hook(client._state, ClosingHook(client, on_unauthorized=False))

    # WHEN it sends
    with pytest.raises(ConnectionFailedError) as raised:
        run_sync(client._state, request(client._state, "GET", URL))

    # THEN the request is refused after the hook, before anything is sent
    assert_refused(raised.value, "GET", first_send=True)
    assert seen == []
    sync_http(client._state).close()


def test_a_resend_refused_after_a_401_is_not_unsent():
    # GIVEN a Client whose request is answered 401 and whose hook's 401 call closes it
    seen: list[str] = []

    def unauthorized(sent: httpx2.Request) -> httpx2.Response:
        seen.append(sent.method)
        return httpx2.Response(401, json={"detail": "synthetic"})

    client = build_client(Client, handler=unauthorized)
    install_session_hook(client._state, ClosingHook(client, on_unauthorized=True))

    # WHEN it sends
    with pytest.raises(ConnectionFailedError) as raised:
        run_sync(client._state, request(client._state, "GET", URL))

    # THEN the resend is refused; the first send went out, so the failure isn't unsent
    assert_refused(raised.value, "GET", first_send=False)
    assert seen == ["GET"]
    sync_http(client._state).close()


# A closed client with a stale stored session


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(session_path=session_dir)


def test_a_closed_client_sends_no_refresh_and_leaves_its_stale_session_as_it_was(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    # GIVEN a client logged in from a stored session that is now past its expiry
    support.refuse_prompts(monkeypatch)
    session_file = session_dir / "robinhood.session.json"
    support.write_session_file(
        session_file, support.saved_record(issued_at=harness_run.clock.now(), expires_in=3600)
    )
    support.accept_check(http)
    logged_out_client.login()
    http.reset()
    harness_run.clock.sleep(3601)
    http.post(support.TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})
    stored = session_file.read_bytes()
    session = logged_out_client._state.get(SessionState).current
    assert session is not None

    # WHEN it is closed, then makes a hooked request
    logged_out_client.close()
    with pytest.raises(ConnectionFailedError) as raised:
        logged_out_client.fetch_sample()

    # THEN refused before the hook: no refresh sent, the file and the pair as they were
    assert_refused(raised.value, "GET", first_send=True)
    assert http.calls == []
    assert session_file.read_bytes() == stored
    after = logged_out_client._state.get(SessionState).current
    assert after is not None
    assert after.record.same_pair(session.record)


# The close docstrings


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_close_docstring_says_what_a_later_call_raises_whichever_httpx2_client(
    cls: type[Client | AsyncClient],
):
    paragraphs = (inspect.getdoc(cls.close) or "").split("\n\n")
    names = ("``ConnectionFailedError``", "``http_client``", "``stream_quotes``", "request")

    later = [p for p in paragraphs if all(name in p for name in names)]

    assert len(later) == 1, f"{cls.__name__}.close: {len(later)} paragraphs on later calls"
