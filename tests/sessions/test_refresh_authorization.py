"""No refresh grant during use carries an ``Authorization`` header, on both clients.

Each case logs the guarded client in from a stored session whose check is accepted, so the
client holds the planted access token and sends it on its other requests, then brings the
session to one trigger: a renewal by the clock before a call, the keep-alive, the renewal
after a 401, and ``refresh_token()``. The mock's records are cleared after the login.
Login's refused point is ``test_refresh_grant``'s and the full login ``test_full_login``'s.
Every token is synthetic (``support``, ``renewal_support``).
"""

from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client, LoginKind
from tests.conftest import HttpMock, sent
from tests.harness import HarnessRun
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    SAMPLE_URL,
    GuardedClient,
    refresh_answer,
)
from tests.sessions.support import PLANTED_ACCESS_TOKEN, TOKEN_URL

pytestmark = pytest.mark.unit

LIFETIME = 3600
DAY = 86400
WEEK = 7 * DAY
TOKEN_POST = ("POST", TOKEN_URL)
SAMPLE_GET = ("GET", SAMPLE_URL)
PLANTED_AUTHORIZATION = f"Bearer {PLANTED_ACCESS_TOKEN}"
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


def log_in_from_file(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    *,
    expires_in: int,
) -> None:
    """A stored-session login of the planted pair, issued now; the mock is cleared."""
    support.write_session_file(
        session_file,
        support.saved_record(issued_at=harness_run.clock.now(), expires_in=expires_in),
    )
    support.accept_check(http)
    client.login()
    assert client.get_login_state().kind is LoginKind.STORED_SESSION
    assert harness_run.client._state.headers()["Authorization"] == PLANTED_AUTHORIZATION
    http.reset()


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


def authorizations(http: HttpMock) -> list[str | None]:
    """The ``Authorization`` each request carried, in order; ``None`` for none."""
    return [call.request.headers.get("Authorization") for call in http.calls]


def assert_refresh_grant(http: HttpMock, index: int) -> None:
    assert sent(http.calls[index])[2]["grant_type"] == "refresh_token"


# A renewal by the clock before a call: near expiry, past it, and long past it


@pytest.mark.parametrize(
    "elapsed",
    [LIFETIME - 30, LIFETIME + 1, 30 * DAY],
    ids=["inside-margin", "past-expiry", "idle-30-days"],
)
def test_a_renewal_before_a_call_carries_no_authorization(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    elapsed: int,
) -> None:
    log_in_from_file(harness_run, logged_out_client, http, session_file, expires_in=LIFETIME)
    harness_run.clock.sleep(elapsed)
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})

    logged_out_client.fetch_sample()

    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert_refresh_grant(http, 0)
    assert authorizations(http) == [None, NEW_AUTHORIZATION]


# The keep-alive: a session not yet stale, past the default keep-alive age


def test_a_keep_alive_renewal_carries_no_authorization(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_from_file(harness_run, logged_out_client, http, session_file, expires_in=WEEK)
    harness_run.clock.sleep(DAY + 1)
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})

    logged_out_client.fetch_sample()

    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert_refresh_grant(http, 0)
    assert authorizations(http) == [None, NEW_AUTHORIZATION]


# The renewal after a 401: the refused token is not sent with the refresh


def test_the_renewal_after_a_401_carries_no_authorization(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_from_file(harness_run, logged_out_client, http, session_file, expires_in=LIFETIME)
    http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})

    logged_out_client.fetch_sample()

    assert requests_sent(http) == [SAMPLE_GET, TOKEN_POST, SAMPLE_GET]
    assert_refresh_grant(http, 1)
    assert authorizations(http) == [PLANTED_AUTHORIZATION, None, NEW_AUTHORIZATION]


# refresh_token(), on a fresh session and on one long past its expiry


@pytest.mark.parametrize("elapsed", [0, 30 * DAY], ids=["fresh", "idle-30-days"])
def test_refresh_token_carries_no_authorization(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    elapsed: int,
) -> None:
    log_in_from_file(harness_run, logged_out_client, http, session_file, expires_in=LIFETIME)
    harness_run.clock.sleep(elapsed)
    http.post(TOKEN_URL, json=refresh_answer())

    logged_out_client.refresh_token()

    assert requests_sent(http) == [TOKEN_POST]
    assert_refresh_grant(http, 0)
    assert authorizations(http) == [None]
