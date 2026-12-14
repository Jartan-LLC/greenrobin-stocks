"""The guarded client, the bound client pair, refresh answers, failures and checks of renewal tests.

Renewal acts only on a client a ``_sessions`` login installed the session hook on, so
``GuardedClient`` and ``AsyncGuardedClient`` add one guarded, hooked method, ``fetch_sample``: a
request for the renewal tests that depends on no area. ``bound_clients`` gives the pair built with
fixed constructor settings, for a test module's ``harness_clients`` override, and
``async_guarded_client`` one ``AsyncGuardedClient`` on an async handler. Every token is synthetic,
made of letters, digits and ``-`` (the planted values are ``support``'s); the refresh answers have
the token answer's shape, which a refresh is assumed to share with a login.

The module holds definitions only: pytest imports it under ``--doctest-modules``, and a
``spawn`` child re-imports it.
"""

from collections.abc import Callable, Coroutine
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestTimeoutError,
    RetryLaterError,
)
from greenrobin_stocks._core import ClientState, requires_login
from greenrobin_stocks._request import JSONValue, request
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._sessions import wire
from greenrobin_stocks._sessions.record import SessionRecord
from greenrobin_stocks._sessions.state import OutcomeKind, RenewalOutcome, SessionState
from tests.conftest import Call, HttpMock, sent
from tests.harness import FakeClock
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    requests_sent,
    token_answer,
)

SAMPLE_URL = f"{wire.API}/synthetic-sample/"

# The pair a refresh rotates to, and a pair another sharer saved meanwhile.
NEW_ACCESS_TOKEN = "acc-Rn7Qw2"  # noqa: S105 -- synthetic
NEW_REFRESH_TOKEN = "ref-Rn4Kd8"  # noqa: S105 -- synthetic
OTHER_ACCESS_TOKEN = "acc-Ot3Hs6"  # noqa: S105 -- synthetic
OTHER_REFRESH_TOKEN = "ref-Ot8Lp1"  # noqa: S105 -- synthetic
PLANTED = (
    PLANTED_ACCESS_TOKEN,
    PLANTED_REFRESH_TOKEN,
    PLANTED_DEVICE_TOKEN,
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
)

# Refresh failures before its connection is made, so nothing reaches Robinhood, each with the
# request path's exception it raises; ``NOT_CONNECTED_IDS`` names them for parametrize.
NOT_CONNECTED: tuple[tuple[httpx2.TransportError, type[RequestFailedError]], ...] = (
    (httpx2.ConnectError("synthetic: connection refused"), ConnectionFailedError),
    (httpx2.ConnectTimeout("synthetic"), RequestTimeoutError),
    (httpx2.PoolTimeout("synthetic"), RequestTimeoutError),
)
NOT_CONNECTED_IDS = ("refused", "connect-timeout", "pool-timeout")

# The lifetime and scope Robinhood's refresh answers carry here.
ANSWER_EXPIRES_IN = 734000
ANSWER_SCOPE = "internal"


class GuardedClient(Client):
    """A ``Client`` with one guarded, hooked GET of ``SAMPLE_URL``."""

    @requires_login
    def fetch_sample(self) -> JSONValue | None:
        """Send one hooked GET of ``SAMPLE_URL``; logged in only."""
        return self._run(request(self._state, "GET", SAMPLE_URL, hooked=True))


class AsyncGuardedClient(AsyncClient):
    """An ``AsyncClient`` with the coroutine twin of ``GuardedClient.fetch_sample``."""

    @requires_login
    async def fetch_sample(self) -> JSONValue | None:
        """Send one hooked GET of ``SAMPLE_URL``; logged in only."""
        return await self._run(request(self._state, "GET", SAMPLE_URL, hooked=True))


def bound_clients(**settings: Any) -> tuple[type[GuardedClient], type[AsyncGuardedClient]]:
    """The guarded pair, each built with ``settings`` as constructor keywords."""

    class BoundClient(GuardedClient):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**settings, **kwargs)

    class AsyncBoundClient(AsyncGuardedClient):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**settings, **kwargs)

    return BoundClient, AsyncBoundClient


AsyncHandler = Callable[[httpx2.Request], Coroutine[None, None, httpx2.Response]]


def async_guarded_client(handler: AsyncHandler, **settings: Any) -> AsyncGuardedClient:
    """An ``AsyncGuardedClient`` built with ``settings``, whose requests an async handler answers.

    The handler is awaited on the running loop, so it can wait on an ``asyncio.Event`` that
    another task sets. The client is logged out and runs on a new ``FakeClock``.
    """
    transport = httpx2.MockTransport(handler)
    client = bound_clients(**settings)[1](
        http_client=httpx2.AsyncClient(transport=transport, follow_redirects=True, timeout=None)
    )
    client._state.set_clock(FakeClock())
    return client


def refresh_answer(
    *, access_token: str = NEW_ACCESS_TOKEN, refresh_token: str = NEW_REFRESH_TOKEN
) -> dict[str, JSONValue]:
    """Robinhood's answer to a refresh it accepts: the rotated pair, its lifetime and scope."""
    return token_answer(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=ANSWER_EXPIRES_IN,
        scope=ANSWER_SCOPE,
    )


def pair_record(
    access_token: str | None,
    refresh_token: str | None,
    *,
    device_token: str | None = PLANTED_DEVICE_TOKEN,
) -> SessionRecord:
    """A record of the given pair, with no age, lifetime or scope."""
    return SessionRecord(
        token_type="Bearer",  # noqa: S106 -- a token type, not a secret
        access_token=access_token,
        refresh_token=refresh_token,
        device_token=device_token,
        issued_at=None,
        expires_in=None,
        scope=None,
        username=None,
    )


def refresh_posts(calls: list[Call]) -> list[dict[str, Any]]:
    """The JSON bodies of every refresh grant among the mock's recorded calls, in order."""
    bodies = [sent(call)[2] for call in calls if str(call.request.url) == wire.TOKEN_URL]
    return [body for body in bodies if body.get("grant_type") == "refresh_token"]


def outcome_left(state: ClientState, stale: SessionRecord) -> RenewalOutcome:
    """The outcome ``renew`` returns for the session a step left; callers read its session."""
    session = state.get(SessionState).current
    moved = session is not None and not session.record.same_pair(stale)
    kind = OutcomeKind.ADOPTED if moved else OutcomeKind.SUPERSEDED
    return RenewalOutcome(kind, session)


def assert_held_off(client: GuardedClient, http: HttpMock, left: float) -> None:
    """A call within the hold: retry later with ``left`` seconds of it, and nothing sent.

    After a 401 too: the refused pair is stale, so the call renews before it is sent.
    """
    http.reset()
    with pytest.raises(RetryLaterError) as excinfo:
        client.fetch_sample()
    assert requests_sent(http) == []
    error = excinfo.value
    assert (error.method, error.url) == ("POST", redacted_url(wire.TOKEN_URL))
    assert (error.status, error.body, error.retry_after) == (None, None, left)


def assert_the_call_renews(client: GuardedClient, http: HttpMock) -> None:
    """A call that sends the refresh first, Robinhood accepting it, then goes out with the new token.

    After a 401 too: the refused pair is stale, so the call renews before it is sent.
    """
    http.reset()
    http.post(wire.TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})
    assert client.fetch_sample() == {"ok": True}
    assert requests_sent(http) == [("POST", wire.TOKEN_URL), ("GET", SAMPLE_URL)]
    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {NEW_ACCESS_TOKEN}"
