"""The renewal hold's length: as long as ``Retry-After`` asks, at least 60 and at most 900 s.

A refresh answered 429 holds the pair off. Each case sets the hold by one renewal kind, the
keep-alive's (the call goes ahead with the current token) or the session hook's before the
request (the call raises), then checks the hold on the fake clock: a call 1 s after the
refresh and one 1 s before the hold ends each raise ``RetryLaterError`` with the time left
and send nothing, and the first call once it ends sends the refresh. The expected holds are
literals, not read from the code, so a cap that moved would fail here.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from greenrobin_stocks import AsyncClient, Client, RetryLaterError
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._sessions import renewal
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    SAMPLE_URL,
    GuardedClient,
    refresh_answer,
)
from tests.sessions.support import TOKEN_URL

pytestmark = pytest.mark.unit

AGE = 3600
SAMPLE_GET = ("GET", SAMPLE_URL)
TOKEN_POST = ("POST", TOKEN_URL)
SAMPLE_ANSWER = {"ok": True}
REFUSED = {"detail": "synthetic: too many requests"}

# The answer's Retry-After, in seconds, and the hold it sets.
HOLDS = pytest.mark.parametrize(
    ("asked", "hold"),
    [(30, 60), (600, 600), (900, 900), (901, 900), (86400, 900)],
    ids=["below-the-floor", "between", "at-the-cap", "just-above-the-cap", "a-day"],
)


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def harness_clients(session_dir: Path) -> tuple[type[Client], type[AsyncClient]]:
    return renewal_support.bound_clients(session_path=session_dir, keep_alive_age=AGE)


@pytest.fixture(autouse=True)
def _no_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    support.refuse_prompts(monkeypatch)


def requests_sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


def log_in(
    client: GuardedClient, http: HttpMock, session_file: Path, issued_at: float, expires_in: int
) -> None:
    """A stored-session login of the planted pair; the mock is cleared."""
    support.write_session_file(
        session_file, support.saved_record(issued_at=issued_at, expires_in=expires_in)
    )
    support.accept_check(http)
    client.login()
    http.reset()


def answer_the_refresh_429(http: HttpMock, asked: int) -> None:
    http.post(TOKEN_URL, status=429, headers={"Retry-After": str(asked)}, json=REFUSED)


def set_by_the_keep_alive(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path, asked: int
) -> None:
    """The keep-alive's refresh is answered 429, and the call goes ahead.

    The session is due for the keep-alive at the call, and stale by the renewal's margin 1 s
    later, so the next call needs a renewal the hold holds off.
    """
    expires_in = AGE + renewal.RENEW_MARGIN_SECONDS + 2
    log_in(client, http, session_file, harness_run.clock.now(), expires_in)
    harness_run.clock.sleep(AGE + 1)
    answer_the_refresh_429(http, asked)
    http.get(SAMPLE_URL, json=SAMPLE_ANSWER)

    assert client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]


def set_by_a_hooked_renewal(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path, asked: int
) -> None:
    """The session is stale at the call; its refresh is answered 429, and the call raises."""
    lifetime = AGE
    log_in(client, http, session_file, harness_run.clock.now(), lifetime)
    harness_run.clock.sleep(lifetime + 1)
    answer_the_refresh_429(http, asked)

    with pytest.raises(RetryLaterError) as excinfo:
        client.fetch_sample()

    assert excinfo.value.status == 429
    assert requests_sent(http) == [TOKEN_POST]


SetHold = Callable[[HarnessRun, GuardedClient, HttpMock, Path, int], None]
SET_BY = pytest.mark.parametrize(
    "set_hold",
    [set_by_the_keep_alive, set_by_a_hooked_renewal],
    ids=["keep-alive", "hooked"],
)


def assert_held(client: GuardedClient, http: HttpMock, left: float) -> None:
    """A call within the hold: retry later with ``left`` seconds of it, nothing sent."""
    http.reset()

    with pytest.raises(RetryLaterError) as excinfo:
        client.fetch_sample()

    assert requests_sent(http) == []
    error = excinfo.value
    assert (error.method, error.url) == ("POST", redacted_url(TOKEN_URL))
    assert (error.status, error.body, error.retry_after) == (None, None, left)


def assert_the_call_renews(client: GuardedClient, http: HttpMock) -> None:
    """A call that sends the refresh, Robinhood accepting it, then goes out with the new token."""
    http.reset()
    http.post(TOKEN_URL, json=refresh_answer())
    http.get(SAMPLE_URL, json=SAMPLE_ANSWER)

    assert client.fetch_sample() == SAMPLE_ANSWER

    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {NEW_ACCESS_TOKEN}"


@SET_BY
@HOLDS
def test_a_refresh_answered_429_holds_renewal_off_for_retry_after_within_its_bounds(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    set_hold: SetHold,
    asked: int,
    hold: int,
) -> None:
    # GIVEN a refresh answered 429 with Retry-After ``asked``, which holds the pair off
    set_hold(harness_run, logged_out_client, http, session_file, asked)

    # WHEN a call needs a renewal 1 s later, and 1 s before the hold ends, THEN each is held off
    harness_run.clock.sleep(1)
    assert_held(logged_out_client, http, left=hold - 1)
    harness_run.clock.sleep(hold - 2)
    assert_held(logged_out_client, http, left=1)

    # AND the first call once the hold ends sends the refresh
    harness_run.clock.sleep(1)
    assert_the_call_renews(logged_out_client, http)


def test_the_cap_is_the_named_constant() -> None:
    assert renewal.MAX_RENEWAL_HOLD_SECONDS == 900
