"""After a 401 on the session's current pair, the next request renews before it is sent.

A 401 to a request that carried the current pair marks that pair refused, so the next call's
``before_request`` renews first, under the hold rules a stale session follows: within a hold
nothing is sent, past it the refresh goes before the call. A 401 to an older pair marks nothing,
and a pair that a renewal or a login replaces carries no mark. Each case logs the guarded client
in through a ``_sessions`` login, so the session hook is installed, on both clients; every token
is synthetic (``support``, ``renewal_support``).
"""

from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, Client, RetryLaterError
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._sessions.renewal import KEEP_ALIVE_RETRY_SECONDS
from greenrobin_stocks._sessions.state import Session, SessionState
from tests.conftest import HttpMock
from tests.harness import HarnessRun, build_client
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    OTHER_ACCESS_TOKEN,
    SAMPLE_URL,
    GuardedClient,
    refresh_answer,
    refresh_posts,
)
from tests.sessions.support import (
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
    USERNAME,
)

pytestmark = pytest.mark.unit

# The stored token's lifetime, in seconds: every call here is made well inside it.
LIFETIME = 3600
SAMPLE_GET = ("GET", SAMPLE_URL)
TOKEN_POST = ("POST", TOKEN_URL)
OLD_AUTHORIZATION = f"Bearer {PLANTED_ACCESS_TOKEN}"
NEW_AUTHORIZATION = f"Bearer {NEW_ACCESS_TOKEN}"


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(session_path=session_dir)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


def authorizations(http: HttpMock) -> list[str | None]:
    return [
        call.request.headers.get("Authorization")
        for call in http.calls
        if str(call.request.url) == SAMPLE_URL
    ]


def refuse_the_401s_renewal(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    """Log in from a stored session; its first call is answered 401 and the refresh 503.

    The call raises ``RetryLaterError`` and the pair is held off for
    ``KEEP_ALIVE_RETRY_SECONDS``. The mock's records are cleared afterwards.
    """
    log_in_from_file(harness_run, client, http, session_file)
    answer_401(http)
    http.post(TOKEN_URL, status=503, json={"detail": "synthetic: later"})
    with pytest.raises(RetryLaterError):
        client.fetch_sample()
    assert requests_sent(http) == [SAMPLE_GET, TOKEN_POST]
    http.reset()


def log_in_from_file(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    """A stored-session login of a token issued now for ``LIFETIME``; records cleared."""
    support.write_session_file(
        session_file,
        support.saved_record(
            issued_at=harness_run.clock.now(), expires_in=LIFETIME, username=USERNAME
        ),
    )
    support.accept_check(http)
    client.login()
    http.reset()


def answer_401(http: HttpMock) -> None:
    http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})


# Past the hold, the refresh goes before the call's first send


def test_after_a_401_whose_renewal_failed_the_next_call_renews_before_it_is_sent(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a pair refused with a 401, whose renewal was answered 503
    refuse_the_401s_renewal(harness_run, logged_out_client, http, session_file)

    # WHEN the next call is made once the hold has passed, Robinhood accepting the refresh
    harness_run.clock.sleep(KEEP_ALIVE_RETRY_SECONDS + 1)
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})
    assert logged_out_client.fetch_sample() == {"ok": True}

    # THEN the refresh was sent first, and the call went out once, with the new token
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert authorizations(http) == [NEW_AUTHORIZATION]


# Within the hold, the call is refused before anything is sent


def test_within_the_hold_a_call_after_a_401_raises_retry_later_and_sends_nothing(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a pair refused with a 401, whose renewal was answered 503
    refuse_the_401s_renewal(harness_run, logged_out_client, http, session_file)

    # WHEN the next call is made within the hold
    harness_run.clock.sleep(10)
    answer_401(http)
    with pytest.raises(RetryLaterError) as excinfo:
        logged_out_client.fetch_sample()

    # THEN it raises retry-later for the refresh, with the hold's time left, and sends nothing
    assert http.calls == []
    error = excinfo.value
    assert (error.method, error.url) == ("POST", redacted_url(TOKEN_URL))
    assert (error.status, error.body) == (None, None)
    assert error.retry_after == KEEP_ALIVE_RETRY_SECONDS - 10


# A 401 to an older pair than the current one marks nothing


@pytest.mark.parametrize("kind", ["Client", "AsyncClient"])
def test_a_401_to_an_older_pair_adds_no_refresh_to_the_next_call(
    http: HttpMock, session_dir: Path, kind: str
) -> None:
    # GIVEN a client whose session moves on to a new pair while its first request is in flight
    states: list[Any] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        if str(request.url) == SAMPLE_URL and not authorizations(http):
            state = states[0]
            sessions = state.get(SessionState)
            current = sessions.current
            renewed = renewal_support.pair_record(NEW_ACCESS_TOKEN, NEW_REFRESH_TOKEN)
            state.set_header("Authorization", NEW_AUTHORIZATION)
            sessions._set_current(Session(renewed, current.kind, current.session_file))
        return http.handle(request)

    sync_cls, async_cls = renewal_support.bound_clients(session_path=session_dir)
    client = build_client(
        sync_cls if kind == "Client" else async_cls, handler=handler, logged_in=False
    )
    states.append(client._state)
    support.call(
        client,
        "login_with_tokens",
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )
    answer_401(http)
    http.get(SAMPLE_URL, json={"ok": True})
    # A refresh would be accepted, so one sent shows in the requests rather than as a failure.
    http.post(TOKEN_URL, json=refresh_answer())

    # WHEN the first call is answered 401 for the old pair and resent, and a second call follows
    assert support.call(client, "fetch_sample") == {"ok": True}
    assert support.call(client, "fetch_sample") == {"ok": True}

    # THEN neither call sent a refresh: the second went out once, with the new pair
    assert refresh_posts(http.calls) == []
    assert requests_sent(http) == [SAMPLE_GET, SAMPLE_GET, SAMPLE_GET]
    assert authorizations(http) == [OLD_AUTHORIZATION, NEW_AUTHORIZATION, NEW_AUTHORIZATION]


# A renewal that succeeds, or a login, leaves no mark behind


def test_after_a_401_whose_renewal_succeeded_the_next_call_sends_no_refresh(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a call answered 401, renewed and resent
    log_in_from_file(harness_run, logged_out_client, http, session_file)
    answer_401(http)
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})
    assert logged_out_client.fetch_sample() == {"ok": True}
    http.reset()

    # WHEN the next call is made, a second refresh accepted if one were sent
    http.get(SAMPLE_URL, json={"ok": True})
    http.post(TOKEN_URL, json=refresh_answer(access_token=OTHER_ACCESS_TOKEN))
    assert logged_out_client.fetch_sample() == {"ok": True}

    # THEN it went out once, with the new token, and no second refresh
    assert requests_sent(http) == [SAMPLE_GET]
    assert authorizations(http) == [NEW_AUTHORIZATION]


def test_a_login_that_takes_the_refused_pair_again_clears_its_mark(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a pair refused with a 401, whose renewal was answered 503
    refuse_the_401s_renewal(harness_run, logged_out_client, http, session_file)

    # WHEN, within the hold, a stored-session login takes the same pair, its check accepted
    harness_run.clock.sleep(10)
    support.accept_check(http)
    logged_out_client.login()
    http.reset()
    http.get(SAMPLE_URL, json={"ok": True})
    assert logged_out_client.fetch_sample() == {"ok": True}

    # THEN the next call went out with that pair, and no refresh
    assert requests_sent(http) == [SAMPLE_GET]
    assert authorizations(http) == [OLD_AUTHORIZATION]
