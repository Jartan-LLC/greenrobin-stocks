"""Renewal during use that fails: the full-login exception, retry later, and the dead pair.

Each case logs the guarded client in through a ``_sessions`` login, so the session hook is
installed, then needs a renewal by one of its two triggers: before the request, with the clock
past the token's lifetime, or after a 401 to a session the clock hasn't expired. No case may
send a login, verification or approval request, or ask anything on the terminal. The mock's
records are cleared after the login, so ``http.calls`` holds only what the calls sent.
"""

from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    FullLoginRequiredError,
    LoginKind,
    RequestFailedError,
    RequestRefusedError,
    RetryLaterError,
)
from greenrobin_stocks._request.errors import unsent
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._sessions.errors import _FULL_LOGIN_MESSAGE
from greenrobin_stocks._sessions.renewal import KEEP_ALIVE_RETRY_SECONDS
from greenrobin_stocks._sessions.state import SessionState
from tests.conftest import HttpMock, sent
from tests.harness import HarnessRun
from tests.request.support import fail_in_a_request_hook
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    NOT_CONNECTED,
    NOT_CONNECTED_IDS,
    PLANTED,
    SAMPLE_URL,
    GuardedClient,
    refresh_answer,
    refresh_posts,
)
from tests.sessions.support import (
    CHECK_URL,
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
    USERNAME,
    token_answer,
)

pytestmark = pytest.mark.unit

LIFETIME = 3600
SAMPLE_GET = ("GET", SAMPLE_URL)
TOKEN_POST = ("POST", TOKEN_URL)
FULL_ACCESS_TOKEN = "acc-Fu5Lq7"  # noqa: S105 -- synthetic
TRIGGERS = pytest.mark.parametrize("trigger", ["before-request", "after-401"])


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
    # Nothing is asked on the terminal.
    support.refuse_prompts(monkeypatch)


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


def assert_no_login_request(http: HttpMock) -> None:
    """Only the call itself and refresh grants were sent: no login or verification."""
    for call in http.calls:
        method, url, body = sent(call)
        assert (method, url) in {SAMPLE_GET, TOKEN_POST}
        if url == TOKEN_URL:
            assert body["grant_type"] == "refresh_token"


def need_a_renewal(
    harness_run: HarnessRun,
    client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    trigger: str,
) -> bytes:
    """Log in from a stored session and arrange ``trigger``; return the file's bytes.

    Before the request: the clock passes the token's lifetime. After a 401: the clock stays
    inside it and the call is answered 401.
    """
    support.write_session_file(
        session_file,
        support.saved_record(
            issued_at=harness_run.clock.now(), expires_in=LIFETIME, username=USERNAME
        ),
    )
    support.accept_check(http)
    client.login()
    http.reset()
    if trigger == "before-request":
        harness_run.clock.sleep(LIFETIME + 1)
    else:
        http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})
    return session_file.read_bytes()


def sends_before_the_refresh(trigger: str) -> list[tuple[str, str]]:
    return [] if trigger == "before-request" else [SAMPLE_GET]


def assert_full_login_message(error: FullLoginRequiredError) -> None:
    """The fixed message, which holds no token."""
    assert str(error) == _FULL_LOGIN_MESSAGE
    assert not [value for value in PLANTED if value in str(error)]


# A refresh refused or lost raises the full-login exception


ANSWERED_FAILURES = [
    {"status": 400, "json": {"error": "invalid_grant"}},
    {"status": 401, "json": {"detail": "synthetic: refused"}},
]


@TRIGGERS
@pytest.mark.parametrize(
    "reply",
    [
        *ANSWERED_FAILURES,
        {"body": httpx2.ReadTimeout("synthetic")},
        {"body": httpx2.RemoteProtocolError("synthetic: disconnected without an answer")},
    ],
    ids=["400", "401", "timeout", "broken-connection"],
)
def test_a_refresh_refused_or_lost_raises_full_login_required_and_sends_nothing_more(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    trigger: str,
    reply: dict[str, Any],
) -> None:
    # GIVEN a call that needs a renewal, and a refresh that fails as ``reply`` says
    content = need_a_renewal(harness_run, logged_out_client, http, session_file, trigger)
    http.post(TOKEN_URL, **reply)

    # WHEN the call is made
    with pytest.raises(FullLoginRequiredError) as excinfo:
        logged_out_client.fetch_sample()

    # THEN one refresh, not resent; the call's request not sent, or not resent after its 401
    assert requests_sent(http) == [*sends_before_the_refresh(trigger), TOKEN_POST]
    assert session_file.read_bytes() == content
    assert_no_login_request(http)
    assert_full_login_message(excinfo.value)
    cause = excinfo.value.__cause__
    assert isinstance(cause, RequestFailedError)
    if "status" in reply:
        assert isinstance(cause, RequestRefusedError)
        assert (cause.status, cause.body) == (reply["status"], reply["json"])


# A refresh failure that carries no request is taken as sent: the pair may have rotated


def test_a_refresh_failure_raised_from_an_event_hook_raises_full_login_required(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
) -> None:
    # GIVEN a call that needs a renewal, and a refresh failed by an event hook, which may run
    # after the send, so httpx2 sets no request on the failure
    need_a_renewal(harness_run, logged_out_client, http, session_file, "before-request")
    fail_in_a_request_hook(
        logged_out_client._state.http, httpx2.ConnectError("synthetic"), TOKEN_URL
    )

    # WHEN the call is made
    with pytest.raises(FullLoginRequiredError) as excinfo:
        logged_out_client.fetch_sample()

    # THEN the full-login exception, caused by the mapped failure, which isn't marked unsent
    assert_full_login_message(excinfo.value)
    cause = excinfo.value.__cause__
    assert isinstance(cause, ConnectionFailedError)
    assert not unsent(cause)


# No refresh token, or no device token: nothing sent, the full-login exception


def _expiring_file_without_a_refresh_token(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    record = support.saved_record(issued_at=harness_run.clock.now(), expires_in=LIFETIME)
    support.write_session_file(session_file, replace(record, refresh_token=None))
    support.accept_check(http)
    client.login()
    harness_run.clock.sleep(LIFETIME + 1)


def _refresh_token_without_a_device_token(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    client.login_with_tokens(refresh_token=PLANTED_REFRESH_TOKEN)


def _access_token_without_a_refresh_token(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    client.login_with_tokens(access_token=PLANTED_ACCESS_TOKEN, device_token=PLANTED_DEVICE_TOKEN)
    http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})


def _access_token_without_a_device_token(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    client.login_with_tokens(access_token=PLANTED_ACCESS_TOKEN, refresh_token=PLANTED_REFRESH_TOKEN)
    http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})


@pytest.mark.parametrize(
    ("log_in", "expected"),
    [
        (_expiring_file_without_a_refresh_token, []),
        (_refresh_token_without_a_device_token, []),
        (_access_token_without_a_refresh_token, [SAMPLE_GET]),
        (_access_token_without_a_device_token, [SAMPLE_GET]),
    ],
    ids=[
        "before-request-no-refresh-token",
        "before-request-no-device-token",
        "after-401-no-refresh-token",
        "after-401-no-device-token",
    ],
)
def test_a_session_that_cant_be_refreshed_raises_with_no_refresh_sent(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    log_in: Any,
    expected: list[tuple[str, str]],
) -> None:
    # The 401 cases register their reply after the login: clear only the login's records.
    log_in(harness_run, logged_out_client, http, session_file)
    http.calls.clear()

    with pytest.raises(FullLoginRequiredError) as excinfo:
        logged_out_client.fetch_sample()

    assert requests_sent(http) == expected
    assert refresh_posts(http.calls) == []
    assert_full_login_message(excinfo.value)
    assert excinfo.value.__cause__ is None


# 429 and 503 raise retry-later, the session kept, and hold the pair until the wait ends

# The answer's Retry-After headers, and how long they hold the pair.
WAITS = pytest.mark.parametrize(
    ("retry_after", "wait"),
    [
        ({"Retry-After": "30"}, KEEP_ALIVE_RETRY_SECONDS),
        ({"Retry-After": str(2 * KEEP_ALIVE_RETRY_SECONDS)}, 2 * KEEP_ALIVE_RETRY_SECONDS),
        ({}, KEEP_ALIVE_RETRY_SECONDS),
    ],
    ids=["shorter-retry-after", "longer-retry-after", "no-retry-after"],
)


def answer_the_trigger(http: HttpMock, trigger: str) -> None:
    """Clear the mock; after a 401, answer the call 401 again."""
    http.reset()
    if trigger == "after-401":
        http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})


def assert_held_off(client: GuardedClient, http: HttpMock, trigger: str, left: float) -> None:
    """A call within the wait: retry later, ``left`` seconds of it, and no refresh sent."""
    answer_the_trigger(http, trigger)
    with pytest.raises(RetryLaterError) as excinfo:
        client.fetch_sample()
    assert requests_sent(http) == sends_before_the_refresh(trigger)
    error = excinfo.value
    assert (error.method, error.url) == ("POST", redacted_url(TOKEN_URL))
    assert (error.status, error.body, error.retry_after) == (None, None, left)


def assert_the_call_renews(client: GuardedClient, http: HttpMock, trigger: str) -> None:
    """A call that sends the refresh, Robinhood accepting it, then goes out with the new token."""
    answer_the_trigger(http, trigger)
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json={"ok": True})
    assert client.fetch_sample() == {"ok": True}
    assert requests_sent(http) == [*sends_before_the_refresh(trigger), TOKEN_POST, SAMPLE_GET]
    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {NEW_ACCESS_TOKEN}"


@TRIGGERS
@pytest.mark.parametrize("status", [429, 503])
@WAITS
def test_a_refresh_answered_retry_later_holds_the_pair_until_the_wait_ends(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    trigger: str,
    status: int,
    retry_after: dict[str, str],
    wait: int,
) -> None:
    # GIVEN a call that needs a renewal, and a refresh answered ``status``
    content = need_a_renewal(harness_run, logged_out_client, http, session_file, trigger)
    sessions = harness_run.client._state.get(SessionState)
    before = sessions.current
    http.post(TOKEN_URL, status=status, headers=retry_after, json={"detail": "synthetic: later"})

    # WHEN the call is made
    with pytest.raises(RetryLaterError) as excinfo:
        logged_out_client.fetch_sample()

    # THEN retry later: nothing more sent, the session and its file as they were
    assert excinfo.value.status == status
    assert requests_sent(http) == [*sends_before_the_refresh(trigger), TOKEN_POST]
    assert sessions.current == before
    assert session_file.read_bytes() == content
    assert_no_login_request(http)

    # WHEN calls are made within the wait, THEN each raises retry-later with the wait left,
    # sending no refresh
    harness_run.clock.sleep(10)
    assert_held_off(logged_out_client, http, trigger, left=wait - 10)
    harness_run.clock.sleep(wait - 11)
    assert_held_off(logged_out_client, http, trigger, left=1)
    assert sessions.current == before

    # AND the first call after it renews as usual
    harness_run.clock.sleep(1)
    assert_the_call_renews(logged_out_client, http, trigger)


# The caller's own refresh and login are not held: they send the refresh, and its pair ends
# the hold


def assert_a_401_renews(client: GuardedClient, http: HttpMock) -> None:
    """A call answered 401 that sends the refresh, then goes out again with the new token."""
    http.reset()
    http.get(SAMPLE_URL, status=401, json={"detail": "synthetic: token refused"})
    http.post(TOKEN_URL, json=refresh_answer(access_token=FULL_ACCESS_TOKEN))
    http.get(SAMPLE_URL, json={"ok": True})
    assert client.fetch_sample() == {"ok": True}
    assert requests_sent(http) == [SAMPLE_GET, TOKEN_POST, SAMPLE_GET]
    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {FULL_ACCESS_TOKEN}"


def refused_in_the_wait(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path, status: int
) -> None:
    """A renewal before a call whose refresh is answered ``status``; 10 seconds pass."""
    need_a_renewal(harness_run, client, http, session_file, "before-request")
    http.post(TOKEN_URL, status=status, json={"detail": "synthetic: later"})
    with pytest.raises(RetryLaterError):
        client.fetch_sample()
    harness_run.clock.sleep(10)
    assert_held_off(client, http, "before-request", left=KEEP_ALIVE_RETRY_SECONDS - 10)


@pytest.mark.parametrize("status", [429, 503])
def test_the_public_refresh_within_the_wait_sends_the_refresh_and_its_pair_ends_the_hold(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    status: int,
) -> None:
    # GIVEN a pair held off after its refresh was answered ``status``
    refused_in_the_wait(harness_run, logged_out_client, http, session_file, status)

    # WHEN the caller refreshes within the wait, Robinhood accepting it
    http.reset()
    http.post(TOKEN_URL, json=refresh_answer())
    assert logged_out_client.refresh_token() is None

    # THEN the refresh was sent, and the call carries the new token
    assert requests_sent(http) == [TOKEN_POST]
    http.reset()
    http.get(SAMPLE_URL, json={"ok": True})
    assert logged_out_client.fetch_sample() == {"ok": True}
    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {NEW_ACCESS_TOKEN}"

    # AND a 401 within the wait renews the new pair: the hold held only the old one
    assert_a_401_renews(logged_out_client, http)


@pytest.mark.parametrize("status", [429, 503])
def test_a_login_within_the_wait_sends_the_refresh_and_its_pair_ends_the_hold(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    status: int,
) -> None:
    # GIVEN a pair held off after its refresh was answered ``status``
    refused_in_the_wait(harness_run, logged_out_client, http, session_file, status)

    # WHEN the caller logs in from the same stored session within the wait, its check refused
    # and the refresh accepted
    http.reset()
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())
    logged_out_client.login()

    # THEN the check and the refresh were sent: no full login, the new pair current
    assert requests_sent(http) == [("GET", f"{CHECK_URL}?nonzero=true"), TOKEN_POST]
    assert sent(http.calls[1])[2]["grant_type"] == "refresh_token"
    assert logged_out_client.get_login_state().kind is LoginKind.STORED_SESSION
    current = harness_run.client._state.get(SessionState).current
    assert current is not None
    assert current.record.access_token == NEW_ACCESS_TOKEN

    # AND a 401 within the wait renews the new pair: the hold held only the old one
    assert_a_401_renews(logged_out_client, http)


# A refresh that never connected holds no renewal: the next call sends it again


@TRIGGERS
@pytest.mark.parametrize(("failure", "raised"), NOT_CONNECTED, ids=NOT_CONNECTED_IDS)
def test_a_refresh_that_never_connected_holds_no_renewal(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    trigger: str,
    failure: httpx2.TransportError,
    raised: type[RequestFailedError],
) -> None:
    # GIVEN a call that needs a renewal, and a refresh whose connection is never made
    need_a_renewal(harness_run, logged_out_client, http, session_file, trigger)
    http.post(TOKEN_URL, body=failure)
    with pytest.raises(raised):
        logged_out_client.fetch_sample()
    assert requests_sent(http) == [*sends_before_the_refresh(trigger), TOKEN_POST]

    # WHEN the next call is made at once, THEN it sends the refresh and renews
    assert_the_call_renews(logged_out_client, http, trigger)


# Later calls raise without sending until a login succeeds


@TRIGGERS
def test_after_the_exception_later_calls_raise_unsent_until_a_login_succeeds(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    trigger: str,
) -> None:
    # GIVEN a client that raised the full-login exception on a refused refresh
    need_a_renewal(harness_run, logged_out_client, http, session_file, trigger)
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})
    with pytest.raises(FullLoginRequiredError):
        logged_out_client.fetch_sample()
    http.reset()

    # WHEN further guarded calls are made
    for _ in range(2):
        with pytest.raises(FullLoginRequiredError) as excinfo:
            logged_out_client.fetch_sample()
        assert_full_login_message(excinfo.value)

    # THEN each raises and sends nothing; the client still reads logged in
    assert http.calls == []
    assert logged_out_client.get_login_state().logged_in is True

    # WHEN the caller logs in again: the stored pair is refused, so a full login follows
    support.refuse_check(http)
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})
    http.post(TOKEN_URL, json=token_answer(access_token=FULL_ACCESS_TOKEN))
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)
    assert logged_out_client.get_login_state().kind is LoginKind.FULL
    assert requests_sent(http)[0] == ("GET", f"{CHECK_URL}?nonzero=true")

    # THEN guarded calls work again, with the new login's token
    http.get(SAMPLE_URL, json={"ok": True})
    assert logged_out_client.fetch_sample() == {"ok": True}
    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {FULL_ACCESS_TOKEN}"
