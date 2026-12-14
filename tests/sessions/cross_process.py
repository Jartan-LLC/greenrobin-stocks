"""A token endpoint that rotates like Robinhood's, shared by threads, coroutines and processes.

``TokenEndpoint`` answers the three requests a sharer of one session file sends: the refresh grant,
the stored session's check and the guarded sample GET. A refresh with the current refresh token
rotates the pair and is counted; any other refresh token (one already used) is refused with 400. The
check and the sample GET are answered 200 for the current access token and 401 for any other.
Anything else is recorded as unexpected and answered 404, so a login, verification or approval
request shows up there.

Overlap is shown, not hoped for: the first refresh waits until ``hold_for`` requests were answered
401 and ``hold_arrivals`` sharers called ``arrive`` (``arrive_on_renew`` makes each renewal call
it), and after ``hold_checks(count)`` each stored-session check waits until ``count`` checks have
arrived, so every sharer calling ``login()`` has loaded the file before any check is answered. After
``hold_samples()``, every sample GET after the first rotation waits until ``release_samples()``, so
a test can act between two rotations. Each hold is bounded by ``HOLD_SECONDS``;
``Counts.hold_timed_out`` says whether one had to give up.

In-process tests use ``handle`` (a ``MockTransport`` handler for a ``Client``) or
``handle_async`` (for an ``AsyncClient``, waiting on the event loop instead of blocking it).
Across processes, ``EndpointManager`` serves one endpoint from a ``spawn`` manager process;
``run_sharer`` is the child target, whose client forwards each request to the endpoint's
proxy, so the endpoint is the only transport a child has. ``hold_lock`` is the target of a
child that takes the session file's locks and holds them until it is killed, and
``log_in_by_token`` of one that makes a token login on the shared file. Every token is synthetic, of
letters, digits and ``-``; session files live under the test's ``tmp_path``.

The module holds definitions only: pytest imports it under ``--doctest-modules``, and every
``spawn`` child, the manager's included, re-imports it.
"""

import asyncio
import json
import threading
import time
from collections.abc import MutableSequence
from dataclasses import dataclass
from multiprocessing.managers import SyncManager
from multiprocessing.synchronize import Event
from pathlib import Path
from typing import Literal, Protocol, cast

import httpx2
import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._core import ClientState, Routine, SystemClock, run_sync
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._sessions import locking, refresh, renewal, store, wire
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.state import RenewalOutcome, Trigger
from tests.harness import Handler, build_client
from tests.sessions.renewal_support import (
    ANSWER_EXPIRES_IN,
    ANSWER_SCOPE,
    SAMPLE_URL,
    GuardedClient,
    bound_clients,
)
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    token_answer,
)

# How long the first refresh waits for the other sharers, and how long a test waits on a
# barrier, a thread or a process, in seconds: a deadlock fails the case instead of hanging.
HOLD_SECONDS = 20.0
WAIT_SECONDS = 60.0
# The calls each process makes in the "rotate" mode, every one of them a renewal.
ROTATIONS = 5

SAMPLE_ANSWER: dict[str, JSONValue] = {"ok": True}
CHECK_ANSWER: dict[str, JSONValue] = {"next": None, "results": []}
REFUSED_TOKEN: dict[str, JSONValue] = {"detail": "synthetic: token refused"}

Pair = tuple[str, str]
INITIAL_PAIR: Pair = (PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN)
Mode = Literal["call", "login", "rotate"]


def rotated_pair(number: int) -> Pair:
    """The access and refresh tokens the endpoint's ``number``-th rotation issues, from 1."""
    return (f"acc-Sh{number}Rt", f"ref-Sh{number}Kq")


def bearer(access_token: str) -> str:
    """The ``Authorization`` header a client sends for ``access_token``."""
    return f"Bearer {access_token}"


@dataclass(frozen=True)
class Counts:
    """What the endpoint saw, at one moment.

    Attributes:
        refreshes: Refreshes it granted, each one rotation.
        refused: Refreshes it refused.
        logins: Token requests that weren't a refresh grant.
        unauthorized: Requests it answered 401.
        checks_refused: Stored-session checks it answered 401.
        unexpected: Every other request, as ``METHOD URL``.
        sample_authorizations: The ``Authorization`` of each sample GET, in order.
        issued: Every pair it accepted, the initial one first.
        hold_timed_out: Whether a hold gave up waiting for the other sharers.
    """

    refreshes: int
    refused: int
    logins: int
    unauthorized: int
    checks_refused: int
    unexpected: tuple[str, ...]
    sample_authorizations: tuple[str | None, ...]
    issued: tuple[Pair, ...]
    hold_timed_out: bool


class TokenEndpoint:
    """Robinhood's token endpoint and two reads, for every sharer of one session file."""

    def __init__(
        self,
        *,
        expired: bool = False,
        refusing: bool = False,
        hold_for: int = 0,
        hold_arrivals: int = 0,
        answer_expires_in: int = ANSWER_EXPIRES_IN,
    ) -> None:
        """Accept ``INITIAL_PAIR``.

        Args:
            expired: Refuse the initial access token from the start (its refresh token
                still works).
            refusing: Refuse every refresh until ``set_refusing(False)``.
            hold_for: The 401s the first refresh waits for.
            hold_arrivals: The arrivals the first refresh waits for.
            answer_expires_in: The ``expires_in`` each refresh answer carries.
        """
        self._condition = threading.Condition()
        self._access: str | None = None if expired else INITIAL_PAIR[0]
        self._refresh = INITIAL_PAIR[1]
        self._refusing = refusing
        self._hold_for = hold_for
        self._hold_arrivals = hold_arrivals
        self._hold_checks = 0
        self._hold_samples = False
        self._checks = 0
        self._held = False
        self._hold_timed_out = False
        self._expires_in = answer_expires_in
        self._arrivals = 0
        self._refreshes = 0
        self._refused = 0
        self._logins = 0
        self._unauthorized = 0
        self._checks_refused = 0
        self._unexpected: list[str] = []
        self._sample_authorizations: list[str | None] = []
        self._issued: list[Pair] = [INITIAL_PAIR]

    def exchange(
        self, method: str, url: str, authorization: str | None, content: bytes
    ) -> tuple[int, JSONValue]:
        """Answer one request: its status and JSON body."""
        return self._exchange(method, url, authorization, content, may_wait=True)

    def _exchange(
        self, method: str, url: str, authorization: str | None, content: bytes, *, may_wait: bool
    ) -> tuple[int, JSONValue]:
        path = url.split("?", 1)[0]
        if method == "POST" and path == wire.TOKEN_URL:
            body: object = json.loads(content) if content else None
            fields = cast("dict[str, object]", body) if isinstance(body, dict) else {}
            if fields.get("grant_type") == "refresh_token":
                return self._grant(fields.get("refresh_token"), may_wait=may_wait)
            with self._condition:
                self._logins += 1
            return 400, {"detail": "synthetic: this endpoint answers refreshes only"}
        if method == "GET" and path in (wire.CHECK_URL, SAMPLE_URL):
            if path == wire.CHECK_URL and may_wait:
                self._hold_check()
            if path == SAMPLE_URL and may_wait:
                self._hold_sample()
            if not self._accepts(authorization, sample=path == SAMPLE_URL):
                return 401, REFUSED_TOKEN
            return 200, SAMPLE_ANSWER if path == SAMPLE_URL else CHECK_ANSWER
        with self._condition:
            self._unexpected.append(f"{method} {url}")
        return 404, {"detail": "synthetic: not found"}

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        """Answer ``request``; a ``MockTransport`` handler for a ``Client``."""
        return self._answer(request, may_wait=True)

    async def handle_async(self, request: httpx2.Request) -> httpx2.Response:
        """Answer ``request`` as ``handle`` does; a held request waits off the loop."""
        if request.method == "POST" and str(request.url) == wire.TOKEN_URL:
            await asyncio.to_thread(self._wait_ready)
        if request.method == "GET" and str(request.url).split("?", 1)[0] == wire.CHECK_URL:
            await asyncio.to_thread(self._hold_check)
        return self._answer(request, may_wait=False)

    def _wait_ready(self) -> None:
        with self._condition:
            self._condition.wait_for(self._ready, HOLD_SECONDS)

    def _hold_check(self) -> None:
        with self._condition:
            self._checks += 1
            self._condition.notify_all()
            if not self._condition.wait_for(
                lambda: self._checks >= self._hold_checks, HOLD_SECONDS
            ):
                self._hold_timed_out = True

    def _hold_sample(self) -> None:
        with self._condition:
            if not self._condition.wait_for(
                lambda: not self._hold_samples or self._refreshes == 0, HOLD_SECONDS
            ):
                self._hold_timed_out = True

    def _answer(self, request: httpx2.Request, *, may_wait: bool) -> httpx2.Response:
        status, body = self._exchange(
            request.method,
            str(request.url),
            request.headers.get("Authorization"),
            request.content,
            may_wait=may_wait,
        )
        return httpx2.Response(status, json=body)

    def arrive(self) -> None:
        """Count one sharer that entered a renewal, for the hold."""
        with self._condition:
            self._arrivals += 1
            self._condition.notify_all()

    def ready(self) -> bool:
        """Whether the hold's 401s and arrivals have all happened."""
        with self._condition:
            return self._ready()

    def expire(self) -> None:
        """Refuse the current access token from now on, as when it expires at Robinhood."""
        with self._condition:
            self._access = None

    def hold_checks(self, count: int) -> None:
        """Answer each stored-session check only once ``count`` checks have arrived."""
        with self._condition:
            self._hold_checks = count

    def hold_samples(self) -> None:
        """Answer no sample GET after the first rotation until ``release_samples()``."""
        with self._condition:
            self._hold_samples = True

    def release_samples(self) -> None:
        """Answer the sample GETs ``hold_samples()`` held, and every later one at once."""
        with self._condition:
            self._hold_samples = False
            self._condition.notify_all()

    def set_refusing(self, refusing: bool) -> None:
        """Refuse every refresh, or go back to rotating."""
        with self._condition:
            self._refusing = refusing

    def counts(self) -> Counts:
        """What the endpoint has seen so far."""
        with self._condition:
            return Counts(
                refreshes=self._refreshes,
                refused=self._refused,
                logins=self._logins,
                unauthorized=self._unauthorized,
                checks_refused=self._checks_refused,
                unexpected=tuple(self._unexpected),
                sample_authorizations=tuple(self._sample_authorizations),
                issued=tuple(self._issued),
                hold_timed_out=self._hold_timed_out,
            )

    def _ready(self) -> bool:
        return self._unauthorized >= self._hold_for and self._arrivals >= self._hold_arrivals

    def _accepts(self, authorization: str | None, *, sample: bool) -> bool:
        with self._condition:
            if sample:
                self._sample_authorizations.append(authorization)
            if self._access is not None and authorization == bearer(self._access):
                return True
            self._unauthorized += 1
            if not sample:
                self._checks_refused += 1
            self._condition.notify_all()
            return False

    def _grant(self, refresh_token: object, *, may_wait: bool) -> tuple[int, JSONValue]:
        with self._condition:
            if not self._held:
                self._held = True
                waited = self._condition.wait_for(self._ready, HOLD_SECONDS if may_wait else 0)
                self._hold_timed_out |= not waited
            if self._refusing or refresh_token != self._refresh:
                self._refused += 1
                return 400, {"error": "invalid_grant"}
            self._refreshes += 1
            access, refresh = rotated_pair(self._refreshes)
            self._access, self._refresh = access, refresh
            self._issued.append((access, refresh))
        return 200, token_answer(
            access_token=access,
            refresh_token=refresh,
            expires_in=self._expires_in,
            scope=ANSWER_SCOPE,
        )


def locked_load(path: Path) -> Routine[SessionRecord | None]:
    """Load the session file as every user of it does: under its locks."""
    held = yield from locking.locked(path)
    try:
        return (yield from store.load(held))
    finally:
        held.release()


class Arriving(Protocol):
    """What counts the renewals that begin: a ``TokenEndpoint``, or a test's own counter."""

    def arrive(self) -> None:
        """Count one renewal that began."""
        ...


def arrive_on_renew(monkeypatch: pytest.MonkeyPatch, endpoint: Arriving) -> None:
    """Make every renewal the session hook starts call ``endpoint.arrive`` as it begins."""
    renew = renewal.renew

    def arriving(
        state: ClientState, stale: SessionRecord, trigger: Trigger
    ) -> Routine[RenewalOutcome]:
        # The public refresh's renewals go through ``renewal.renew`` too; they aren't the hook's.
        if trigger != refresh.TRIGGER:
            endpoint.arrive()
        return (yield from renew(state, stale, trigger))

    monkeypatch.setattr(renewal, "renew", arriving)


class EndpointProxy(Protocol):
    """The endpoint as a child process reaches it, through the manager's proxy."""

    def exchange(
        self, method: str, url: str, authorization: str | None, content: bytes
    ) -> tuple[int, JSONValue]:
        """Answer one request: its status and JSON body."""
        ...

    def expire(self) -> None:
        """Refuse the current access token from now on."""
        ...

    def hold_checks(self, count: int) -> None:
        """Answer each stored-session check only once ``count`` checks have arrived."""
        ...

    def hold_samples(self) -> None:
        """Answer no sample GET after the first rotation until ``release_samples()``."""
        ...

    def release_samples(self) -> None:
        """Answer the sample GETs ``hold_samples()`` held, and every later one at once."""
        ...

    def counts(self) -> Counts:
        """What the endpoint has seen so far."""
        ...


class EndpointManager(SyncManager):
    """A manager serving ``TokenEndpoint`` beside the usual barriers and lists."""


# The endpoint's name in the manager, read with getattr: the manager adds it at run time.
ENDPOINT_TYPEID: str = "TokenEndpoint"
EndpointManager.register(ENDPOINT_TYPEID, TokenEndpoint)


def remote_endpoint(manager: EndpointManager, **settings: int | bool) -> EndpointProxy:
    """A new endpoint in ``manager``'s process, built with ``TokenEndpoint``'s keywords."""
    return cast("EndpointProxy", getattr(manager, ENDPOINT_TYPEID)(**settings))


def forwarding_handler(endpoint: EndpointProxy) -> Handler:
    """A ``MockTransport`` handler that sends each request to ``endpoint`` and nowhere else."""

    def forward(request: httpx2.Request) -> httpx2.Response:
        status, body = endpoint.exchange(
            request.method, str(request.url), request.headers.get("Authorization"), request.content
        )
        return httpx2.Response(status, json=body)

    return forward


@dataclass(frozen=True)
class SharerResult:
    """What one sharer process reports.

    Attributes:
        authorization: The ``Authorization`` its client ended with.
        outcome: ``"ok"``, or what went wrong, as the exception's class and message.
        kind: Its login kind's value at the end, or ``None``.
    """

    authorization: str | None
    outcome: str
    kind: str | None


def run_sharer(
    endpoint: EndpointProxy,
    session_dir: Path,
    barrier: threading.Barrier,
    results: MutableSequence[SharerResult],
    mode: Mode,
) -> None:
    """A child process's work: one ``GuardedClient`` on the shared file, on a real clock.

    The child waits on ``barrier`` twice, so the parent can change the endpoint between the
    two waits: in the ``"call"`` and ``"rotate"`` modes it first logs in from the stored
    session; then it calls ``login()`` (``"login"``), makes one guarded call (``"call"``) or
    ``ROTATIONS`` of them (``"rotate"``). It appends one ``SharerResult``.
    """
    client = build_client(
        bound_clients(session_path=session_dir)[0],
        handler=forwarding_handler(endpoint),
        logged_in=False,
    )
    # A real clock: file-lock waits between processes go through the client's clock.
    client._state.set_clock(SystemClock())
    try:
        results.append(_share(client, barrier, mode))
    except Exception as error:  # reported to the parent, which asserts on every outcome
        results.append(SharerResult(None, f"{type(error).__name__}: {error}", None))
    finally:
        cast("httpx2.Client", client._state.http).close()


def _share(client: GuardedClient, barrier: threading.Barrier, mode: Mode) -> SharerResult:
    if mode != "login":
        client.login()
    barrier.wait(WAIT_SECONDS)
    barrier.wait(WAIT_SECONDS)
    outcome = "ok"
    if mode == "login":
        client.login()
    else:
        for _ in range(ROTATIONS if mode == "rotate" else 1):
            answer = client.fetch_sample()
            if answer != SAMPLE_ANSWER:
                outcome = f"unexpected answer: {answer!r}"
    kind = client.get_login_state().kind
    return SharerResult(
        client._state.headers().get("Authorization"),
        outcome,
        None if kind is None else kind.value,
    )


def log_in_by_token(session_dir: Path, pair: Pair) -> None:
    """A child process's work: a token login of ``pair`` on the shared file, sending nothing."""
    client = build_client(
        bound_clients(session_path=session_dir)[0], handler=sends_nothing, logged_in=False
    )
    client._state.set_clock(SystemClock())
    try:
        client.login_with_tokens(
            access_token=pair[0], refresh_token=pair[1], device_token=PLANTED_DEVICE_TOKEN
        )
    finally:
        cast("httpx2.Client", client._state.http).close()


def hold_lock(session_file: Path, held: Event) -> None:
    """A child process's work: take the session file's locks as a client does, and keep them.

    It sets ``held`` once it holds both, then sleeps without releasing them, for the parent to
    kill it. Its client sends nothing.
    """
    client = build_client(Client, handler=sends_nothing, logged_in=False)
    client._state.set_clock(SystemClock())
    run_sync(client._state, locking.locked(session_file))
    held.set()
    time.sleep(WAIT_SECONDS)


def sends_nothing(request: httpx2.Request) -> httpx2.Response:
    """A ``MockTransport`` handler for a client that must send nothing: any request fails."""
    msg = f"a client that sends nothing sent {request.method} {request.url}"
    raise AssertionError(msg)
