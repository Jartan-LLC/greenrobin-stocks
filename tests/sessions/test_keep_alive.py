"""The keep-alive age on one client at a time, on both clients.

Each case logs the guarded client in through a ``_sessions`` login (a stored-session login
from a file the test writes, or ``login_with_tokens``), which installs the session hook, then
drives the run's fake clock and the suite mock. The mock's records are cleared after the
login, so ``http.calls`` holds only what the calls under test sent. Unless a case says
otherwise the age is ``AGE`` and a session's ``expires_in`` is longer than the age plus
renewal's margin, so expiry alone doesn't renew it. No case may ask on the terminal. Every
token is synthetic (``support``, ``renewal_support``).
"""

import asyncio
import inspect
import json
import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    FullLoginRequiredError,
    LoginKind,
    RetryLaterError,
)
from greenrobin_stocks._sessions import CLIENT_DOC
from greenrobin_stocks._sessions.renewal import (
    KEEP_ALIVE_RETRY_SECONDS,
    MAX_RENEWAL_HOLD_SECONDS,
    RENEW_MARGIN_SECONDS,
)
from greenrobin_stocks._sessions.state import Session, SessionRecord, SessionState
from tests.conftest import HttpMock, sent
from tests.convention import assert_follows_convention
from tests.harness import FakeClock, HarnessRun, build_client
from tests.sessions import renewal_support, support
from tests.sessions.renewal_support import (
    NEW_ACCESS_TOKEN,
    NEW_REFRESH_TOKEN,
    NOT_CONNECTED,
    NOT_CONNECTED_IDS,
    OTHER_ACCESS_TOKEN,
    OTHER_REFRESH_TOKEN,
    SAMPLE_URL,
    GuardedClient,
    refresh_answer,
    refresh_posts,
)
from tests.sessions.support import (
    CHECK_URL,
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_REFRESH_TOKEN,
    TOKEN_URL,
)
from tests.sessions.test_keep_alive_rule import NOT_A_NUMBER, NOT_POSITIVE_OR_FINITE

pytestmark = pytest.mark.unit

AGE = 3600
EXPIRES_IN = 86400
DEFAULT_AGE = 86400
# A lifetime longer than the default age plus renewal's margin.
WEEK = 604800
SAMPLE_GET = ("GET", SAMPLE_URL)
TOKEN_POST = ("POST", TOKEN_URL)
CHECK = ("GET", f"{CHECK_URL}?nonzero=true")
OLD_AUTHORIZATION = f"Bearer {PLANTED_ACCESS_TOKEN}"
NEW_AUTHORIZATION = f"Bearer {NEW_ACCESS_TOKEN}"
OTHER_AUTHORIZATION = f"Bearer {OTHER_ACCESS_TOKEN}"
SAMPLE_ANSWER = {"ok": True}
REFUSED = {"detail": "synthetic: token refused"}


@pytest.fixture
def keep_alive_age() -> object:
    """The clients' ``keep_alive_age``; ``"default"`` builds them without it."""
    return AGE


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


@pytest.fixture
def harness_clients(
    session_dir: Path, keep_alive_age: object
) -> tuple[type[Client], type[AsyncClient]]:
    if keep_alive_age == "default":
        return renewal_support.bound_clients(session_path=session_dir)
    return renewal_support.bound_clients(session_path=session_dir, keep_alive_age=keep_alive_age)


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


def aged(issued_at: float, expires_in: int = EXPIRES_IN) -> SessionRecord:
    """The planted pair, issued at ``issued_at`` for ``expires_in`` seconds."""
    return support.saved_record(issued_at=issued_at, expires_in=expires_in)


def log_in_from_file(
    client: GuardedClient, http: HttpMock, session_file: Path, record: SessionRecord
) -> None:
    """A stored-session login of ``record``, written to the session file; the mock is cleared."""
    support.write_session_file(session_file, record)
    support.accept_check(http)
    client.login()
    assert client.get_login_state().kind is LoginKind.STORED_SESSION
    http.reset()


def log_in_from_tokens(client: GuardedClient) -> None:
    client.login_with_tokens(
        access_token=PLANTED_ACCESS_TOKEN,
        refresh_token=PLANTED_REFRESH_TOKEN,
        device_token=PLANTED_DEVICE_TOKEN,
    )


def log_in_from_four_key_file(client: GuardedClient, http: HttpMock, session_file: Path) -> None:
    support.write_legacy_session_file(session_file)
    support.accept_check(http)
    client.login()
    http.reset()


def current(harness_run: HarnessRun) -> Session:
    session = harness_run.client._state.get(SessionState).current
    assert session is not None
    return session


def answer_sample(http: HttpMock) -> None:
    http.get(SAMPLE_URL, json=SAMPLE_ANSWER)


def renew_by_401(client: GuardedClient, http: HttpMock) -> None:
    """A call answered 401, renewed once and resent; the mock is cleared after it."""
    http.get(SAMPLE_URL, status=401, json=REFUSED)
    http.post(TOKEN_URL, json=refresh_answer())
    answer_sample(http)
    assert client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [SAMPLE_GET, TOKEN_POST, SAMPLE_GET]
    http.reset()


# Past T + A, one refresh before the call, which carries the new token


def test_a_call_past_the_age_refreshes_once_then_sends_with_the_new_token(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a session issued at T, and the clock past T + A
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, json=refresh_answer())
    answer_sample(http)

    # WHEN a guarded call is made
    result = logged_out_client.fetch_sample()

    # THEN one refresh of the stored pair, then the call with the new token: two requests
    assert result == SAMPLE_ANSWER
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert sent(http.calls[0])[2]["refresh_token"] == PLANTED_REFRESH_TOKEN
    assert authorizations(http) == [NEW_AUTHORIZATION]


# Before T + A, no refresh


def test_a_call_before_the_age_sends_no_refresh(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE - 1)
    answer_sample(http)

    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER

    assert requests_sent(http) == [SAMPLE_GET]
    assert authorizations(http) == [OLD_AUTHORIZATION]


# The age restarts at every renewal, whatever made it


def _renewed_by_the_keep_alive(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_from_file(client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, json=refresh_answer())
    answer_sample(http)
    client.fetch_sample()
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    http.reset()


def _renewed_by_expiry(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # Expired well before the age: the expiry renewal comes first, at T + AGE / 2.
    log_in_from_file(client, http, session_file, aged(harness_run.clock.now(), AGE // 2))
    harness_run.clock.sleep(AGE // 2)
    http.post(TOKEN_URL, json=refresh_answer())
    answer_sample(http)
    client.fetch_sample()
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    http.reset()


def _renewed_by_a_401(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_from_file(client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE // 2)
    renew_by_401(client, http)


def _renewed_by_login(
    harness_run: HarnessRun, client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # A stored session far older than the age, refused at the check and refreshed by login().
    support.write_session_file(
        session_file,
        support.saved_record(issued_at=harness_run.clock.now() - 10 * AGE, expires_in=EXPIRES_IN),
    )
    support.refuse_check(http)
    http.post(TOKEN_URL, json=refresh_answer())
    client.login()
    assert requests_sent(http) == [CHECK, TOKEN_POST]
    http.reset()


@pytest.mark.parametrize(
    "renew",
    [_renewed_by_the_keep_alive, _renewed_by_expiry, _renewed_by_a_401, _renewed_by_login],
    ids=["keep-alive", "expiry", "401", "login"],
)
def test_a_call_within_the_age_of_any_renewal_sends_no_refresh(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    renew: Callable[[HarnessRun, GuardedClient, HttpMock, Path], None],
) -> None:
    # GIVEN a session renewed at T2
    renew(harness_run, logged_out_client, http, session_file)

    # WHEN a call is made before T2 + A (and, but for the restart, long past the first T + A)
    harness_run.clock.sleep(AGE - 1)
    answer_sample(http)
    logged_out_client.fetch_sample()

    # THEN no refresh: the call carries the renewed token
    assert requests_sent(http) == [SAMPLE_GET]
    assert authorizations(http) == [NEW_AUTHORIZATION]


# Older than A and expired, one refresh


def test_a_session_both_older_than_the_age_and_expired_refreshes_once(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now(), AGE))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, json=refresh_answer())
    answer_sample(http)

    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER

    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert authorizations(http) == [NEW_AUTHORIZATION]


# A session of unknown age gets no keep-alive until a renewal records its age


def _log_in_from_tokens(client: GuardedClient, http: HttpMock, session_file: Path) -> None:
    log_in_from_tokens(client)


@pytest.mark.parametrize("keep_alive_age", ["default"])
@pytest.mark.parametrize(
    "log_in", [log_in_from_four_key_file, _log_in_from_tokens], ids=["four-key-file", "token-login"]
)
def test_a_session_of_unknown_age_is_renewed_by_age_only_after_a_renewal(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    log_in: Callable[[GuardedClient, HttpMock, Path], None],
) -> None:
    # GIVEN a session of unknown age, with a refresh and a device token, and the default age
    log_in(logged_out_client, http, session_file)
    answer_sample(http)

    # WHEN calls are made as the clock moves on, ten times the default age in all
    for advance in (DEFAULT_AGE + 1, 4 * DEFAULT_AGE, 5 * DEFAULT_AGE - 1):
        harness_run.clock.sleep(advance)
        assert logged_out_client.fetch_sample() == SAMPLE_ANSWER

    # THEN the keep-alive sent no refresh
    assert requests_sent(http) == [SAMPLE_GET] * 3
    assert authorizations(http) == [OLD_AUTHORIZATION] * 3
    http.reset()

    # AND once a 401 renews it, a call past that renewal + the age renews, one refresh before it
    renew_by_401(logged_out_client, http)
    harness_run.clock.sleep(DEFAULT_AGE + 1)
    http.post(
        TOKEN_URL,
        json=refresh_answer(access_token=OTHER_ACCESS_TOKEN, refresh_token=OTHER_REFRESH_TOKEN),
    )
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert sent(http.calls[0])[2]["refresh_token"] == NEW_REFRESH_TOKEN
    assert authorizations(http) == [OTHER_AUTHORIZATION]


# A client the harness marks logged in sends no keep-alive request


@pytest.mark.parametrize("kind", ["Client", "AsyncClient"])
def test_a_client_the_harness_marks_logged_in_sends_no_keep_alive_request(kind: str) -> None:
    # GIVEN the shipped guarded pair, default age, built logged in by the harness's builder
    mock, clock = HttpMock(), FakeClock()
    cls = renewal_support.GuardedClient if kind == "Client" else renewal_support.AsyncGuardedClient
    client = build_client(cls, handler=mock.handle, logged_in=True, clock=clock)
    answer_sample(mock)
    try:
        # WHEN calls are made with the clock ten times the default age on
        for _ in range(2):
            clock.sleep(5 * DEFAULT_AGE)
            assert support.call(client, "fetch_sample") == SAMPLE_ANSWER

        # THEN only the calls' own requests went out: none to a token or login URL
        assert requests_sent(mock) == [SAMPLE_GET] * 2
    finally:
        http = client._state.http
        if isinstance(http, httpx2.Client):
            http.close()
        else:
            asyncio.run(http.aclose())


# A session the keep-alive can't refresh goes out with its access token


@pytest.mark.parametrize("missing", ["refresh_token", "device_token"])
def test_an_old_session_without_a_refresh_or_device_token_sends_no_keep_alive_refresh(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    missing: str,
) -> None:
    # GIVEN a session older than the age that has no refresh token, or no device token
    record = replace(
        support.saved_record(issued_at=harness_run.clock.now(), expires_in=EXPIRES_IN),
        **{missing: None},
    )
    log_in_from_file(logged_out_client, http, session_file, record)
    harness_run.clock.sleep(AGE + 1)
    answer_sample(http)

    # WHEN a guarded call is made
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER

    # THEN no refresh: the call carries the current access token
    assert requests_sent(http) == [SAMPLE_GET]
    assert authorizations(http) == [OLD_AUTHORIZATION]


@pytest.mark.parametrize("missing", ["refresh_token", "device_token"])
@pytest.mark.parametrize("rule", ["expiry", "401"])
def test_renewal_s_expiry_and_401_rules_still_apply_to_a_session_the_keep_alive_leaves(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    missing: str,
    rule: str,
) -> None:
    # GIVEN the same session; then expired by the clock, or answered 401
    record = replace(
        support.saved_record(issued_at=harness_run.clock.now(), expires_in=EXPIRES_IN),
        **{missing: None},
    )
    log_in_from_file(logged_out_client, http, session_file, record)
    if rule == "expiry":
        harness_run.clock.sleep(EXPIRES_IN)
    else:
        harness_run.clock.sleep(AGE + 1)
        http.get(SAMPLE_URL, status=401, json=REFUSED)

    # WHEN a guarded call is made, THEN renewal applies its rule: it can't refresh, so it raises
    with pytest.raises(FullLoginRequiredError):
        logged_out_client.fetch_sample()

    assert refresh_posts(http.calls) == []
    assert requests_sent(http) == ([] if rule == "expiry" else [SAMPLE_GET])


# login() sends no refresh because of the age; the next call renews


def test_login_sends_no_refresh_for_an_old_stored_session_and_the_next_call_renews(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a stored session older than the age
    support.write_session_file(
        session_file,
        support.saved_record(issued_at=harness_run.clock.now() - (AGE + 1), expires_in=EXPIRES_IN),
    )
    support.accept_check(http)

    # WHEN the caller logs in
    logged_out_client.login()

    # THEN only the stored session's check went out
    assert requests_sent(http) == [CHECK]
    http.reset()

    # AND the first guarded call renews, one refresh before it
    http.post(TOKEN_URL, json=refresh_answer())
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert authorizations(http) == [NEW_AUTHORIZATION]


# The default age is 24 hours


@pytest.mark.parametrize("keep_alive_age", ["default"])
@pytest.mark.parametrize(
    ("age", "refreshes"), [(DEFAULT_AGE + 1, 1), (DEFAULT_AGE - 1, 0)], ids=["older", "younger"]
)
def test_with_the_default_a_session_older_than_24_hours_refreshes_and_a_younger_one_doesn_t(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    age: int,
    refreshes: int,
) -> None:
    log_in_from_file(
        logged_out_client,
        http,
        session_file,
        aged(harness_run.clock.now() - age, WEEK),
    )
    http.post(TOKEN_URL, json=refresh_answer())
    answer_sample(http)

    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER

    assert requests_sent(http) == [TOKEN_POST] * refreshes + [SAMPLE_GET]


# None turns the keep-alive off; expiry and 401 renewals still apply


@pytest.mark.parametrize("keep_alive_age", [None])
def test_with_the_keep_alive_off_age_never_refreshes_but_expiry_and_401_still_do(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a session good for a week, and the keep-alive off
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now(), WEEK))
    answer_sample(http)

    # WHEN calls are made at ages far past the default, short of expiry: no refresh
    for _ in range(3):
        harness_run.clock.sleep(2 * DEFAULT_AGE)
        logged_out_client.fetch_sample()
    assert requests_sent(http) == [SAMPLE_GET] * 3
    http.reset()

    # A 401 still renews once
    renew_by_401(logged_out_client, http)

    # And so does expiry, past the renewed token's lifetime
    harness_run.clock.sleep(renewal_support.ANSWER_EXPIRES_IN)
    http.post(
        TOKEN_URL,
        json=refresh_answer(access_token=OTHER_ACCESS_TOKEN, refresh_token=OTHER_REFRESH_TOKEN),
    )
    answer_sample(http)
    logged_out_client.fetch_sample()
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert authorizations(http) == [OTHER_AUTHORIZATION]


# Refused values raise at construction, naming the setting, with nothing sent


def _build(cls: type[Client] | type[AsyncClient], http: HttpMock, value: object) -> None:
    transport = httpx2.MockTransport(http.handle)
    if issubclass(cls, AsyncClient):
        cls(http_client=httpx2.AsyncClient(transport=transport), keep_alive_age=value)  # pyright: ignore[reportArgumentType] -- the refused value is the test
    else:
        cls(http_client=httpx2.Client(transport=transport), keep_alive_age=value)  # pyright: ignore[reportArgumentType] -- the refused value is the test


@pytest.mark.parametrize("cls", [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient])
@pytest.mark.parametrize(
    ("value", "error"),
    [(value, ValueError) for value in NOT_POSITIVE_OR_FINITE]
    + [(value, TypeError) for value in NOT_A_NUMBER],
    ids=repr,
)
def test_a_refused_age_raises_when_the_client_is_built_and_sends_nothing(
    http: HttpMock, cls: type[Client] | type[AsyncClient], value: object, error: type[Exception]
) -> None:
    with pytest.raises(error, match=r"^keep_alive_age must be a positive number"):
        _build(cls, http, value)

    assert http.calls == []


def test_both_constructors_store_the_validated_age() -> None:
    for cls in (greenrobin_stocks.Client, greenrobin_stocks.AsyncClient):
        for given, kept in ((86400, 86400.0), (3600.5, 3600.5), (None, None)):
            client = cls(keep_alive_age=given)
            assert client._state.get(SessionState).keep_alive_age == kept
            assert type(client._state.get(SessionState).keep_alive_age) is type(kept)
            support.call(client, "close")


# Two clients with different ages, only the one with the shorter age refreshes


@pytest.mark.parametrize("kind", ["Client", "AsyncClient"])
def test_of_two_clients_only_the_one_with_the_shorter_age_refreshes(
    tmp_path: Path, kind: str
) -> None:
    def make(age: int) -> tuple[GuardedClient, HttpMock]:
        mock, clock = HttpMock(), FakeClock()
        session_dir = tmp_path / str(age)
        sync_cls, async_cls = renewal_support.bound_clients(
            session_path=session_dir, keep_alive_age=age
        )
        built = build_client(
            sync_cls if kind == "Client" else async_cls,
            handler=mock.handle,
            logged_in=False,
            clock=clock,
        )
        # Both sessions were issued 5400 s ago: between the two ages.
        support.write_session_file(
            session_dir / "robinhood.session.json",
            support.saved_record(issued_at=clock.now() - 5400, expires_in=EXPIRES_IN),
        )
        support.accept_check(mock)
        support.call(built, "login")
        mock.reset()
        mock.post(TOKEN_URL, json=refresh_answer())
        answer_sample(mock)
        return cast("GuardedClient", built), mock

    shorter, shorter_http = make(3600)
    longer, longer_http = make(7200)

    support.call(shorter, "fetch_sample")
    support.call(longer, "fetch_sample")

    assert requests_sent(shorter_http) == [TOKEN_POST, SAMPLE_GET]
    assert requests_sent(longer_http) == [SAMPLE_GET]


# A keep-alive renewal that can't be made marks the pair dead and raises the full-login exception


@pytest.mark.parametrize(
    "reply",
    [
        {"status": 400, "json": {"error": "invalid_grant"}},
        {"status": 401, "json": {"detail": "synthetic: refused"}},
        {"body": httpx2.ReadTimeout("synthetic")},
        {"body": httpx2.RemoteProtocolError("synthetic: disconnected without an answer")},
        {"json": {"refresh_token": NEW_REFRESH_TOKEN, "token_type": "Bearer"}},
    ],
    ids=["400", "401", "timeout", "broken-connection", "pairless"],
)
def test_a_keep_alive_renewal_that_fails_raises_full_login_and_sends_nothing_more(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    reply: dict[str, Any],
) -> None:
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, **reply)
    answer_sample(http)

    with pytest.raises(FullLoginRequiredError):
        logged_out_client.fetch_sample()

    # The refresh went out once; the call's request, a resend and any login request didn't.
    assert requests_sent(http) == [TOKEN_POST]

    # The pair is dead: the next call raises again and sends nothing.
    assert current(harness_run).dead is not None
    with pytest.raises(FullLoginRequiredError):
        logged_out_client.fetch_sample()
    assert requests_sent(http) == [TOKEN_POST]


# A 429, a 503 or a refresh that never connected leaves the pair: the call goes ahead with it

# Each refresh failure that leaves the pair as it was: the reply, the kind the WARNING names,
# and the exception raised when the session is near expiry.
PAIR_KEPT: tuple[tuple[dict[str, Any], str, type[Exception]], ...] = (
    ({"status": 429, "json": {"detail": "synthetic: busy"}}, "status 429", RetryLaterError),
    ({"status": 503, "json": {"detail": "synthetic: busy"}}, "status 503", RetryLaterError),
    *(({"body": error}, "connection failure", raised) for error, raised in NOT_CONNECTED),
)
PAIR_KEPT_IDS = ("429", "503", *NOT_CONNECTED_IDS)
RENEWAL_LOGGER = "greenrobin_stocks._sessions.renewal"


def warnings_logged(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


def assert_held_call_sends_no_refresh(client: GuardedClient, http: HttpMock) -> None:
    """A call while the keep-alive waits: the call alone, with the old token."""
    http.reset()
    answer_sample(http)
    assert client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [SAMPLE_GET]
    assert authorizations(http) == [OLD_AUTHORIZATION]


def assert_call_renews_the_pair(client: GuardedClient, http: HttpMock, refresh_token: str) -> None:
    """A call that renews ``refresh_token``'s pair first, then goes out with the new token."""
    http.reset()
    http.post(TOKEN_URL, json=refresh_answer())
    answer_sample(http)
    assert client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert sent(http.calls[0])[2]["refresh_token"] == refresh_token
    assert authorizations(http) == [NEW_AUTHORIZATION]


@pytest.mark.parametrize(("reply", "kind", "raised"), PAIR_KEPT, ids=PAIR_KEPT_IDS)
def test_a_keep_alive_renewal_that_left_the_pair_sends_the_call_and_waits_to_try_again(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    caplog: pytest.LogCaptureFixture,
    reply: dict[str, Any],
    kind: str,
    raised: type[Exception],
) -> None:
    # GIVEN a session past the age, not near expiry, whose refresh fails leaving the pair
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now()))
    before, file_bytes = current(harness_run), session_file.read_bytes()
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, **reply)
    answer_sample(http)

    # WHEN a guarded call is made
    with caplog.at_level(logging.WARNING, logger=RENEWAL_LOGGER):
        result = logged_out_client.fetch_sample()

    # THEN the call went out with the old token, the session and its file unchanged
    assert result == SAMPLE_ANSWER
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert authorizations(http) == [OLD_AUTHORIZATION]
    assert current(harness_run) == before
    assert session_file.read_bytes() == file_bytes

    # AND one WARNING names the failure's kind and no token
    messages = warnings_logged(caplog)
    assert len(messages) == 1
    assert f"({kind})" in messages[0]
    for token in (PLANTED_ACCESS_TOKEN, PLANTED_REFRESH_TOKEN, PLANTED_DEVICE_TOKEN):
        assert token not in messages[0]

    # AND a call within the fixed wait sends no refresh and logs nothing more
    harness_run.clock.sleep(KEEP_ALIVE_RETRY_SECONDS - 1)
    with caplog.at_level(logging.WARNING, logger=RENEWAL_LOGGER):
        assert_held_call_sends_no_refresh(logged_out_client, http)
    assert len(warnings_logged(caplog)) == 1

    # AND the first call after it renews the same pair, then goes out with the new token
    harness_run.clock.sleep(1)
    assert_call_renews_the_pair(logged_out_client, http, PLANTED_REFRESH_TOKEN)


# Robinhood's Retry-After, when given, sets the wait instead


@pytest.mark.parametrize("status", [429, 503])
def test_a_keep_alive_renewal_answered_retry_after_waits_that_long_to_try_again(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    status: int,
) -> None:
    # GIVEN a session past the age whose refresh is answered with a Retry-After longer than
    # the fixed wait
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE + 1)
    asked = 5 * KEEP_ALIVE_RETRY_SECONDS
    http.post(TOKEN_URL, status=status, headers={"Retry-After": str(asked)}, json=REFUSED)
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]

    # WHEN calls are made before the wait Robinhood asked for has passed, THEN none renews
    harness_run.clock.sleep(asked - 1)
    assert_held_call_sends_no_refresh(logged_out_client, http)

    # AND the first call after it renews
    harness_run.clock.sleep(1)
    assert_call_renews_the_pair(logged_out_client, http, PLANTED_REFRESH_TOKEN)


# A Retry-After shorter than the fixed wait, 0 or a date already past, waits the fixed wait


@pytest.mark.parametrize(
    "retry_after",
    ["0", "Thu, 01 Jan 1970 00:00:10 GMT", str(KEEP_ALIVE_RETRY_SECONDS // 2)],
    ids=["zero", "past-date", "shorter"],
)
def test_a_keep_alive_renewal_answered_a_short_retry_after_waits_the_fixed_wait(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    retry_after: str,
) -> None:
    # GIVEN a session past the age whose refresh is answered 429 asking for little or no wait
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, status=429, headers={"Retry-After": retry_after}, json=REFUSED)
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]

    # WHEN calls are made within the fixed wait, THEN none renews
    assert_held_call_sends_no_refresh(logged_out_client, http)
    harness_run.clock.sleep(KEEP_ALIVE_RETRY_SECONDS - 1)
    assert_held_call_sends_no_refresh(logged_out_client, http)

    # AND the first call after it renews
    harness_run.clock.sleep(1)
    assert_call_renews_the_pair(logged_out_client, http, PLANTED_REFRESH_TOKEN)


def assert_held_call_raises_retry_later(
    client: GuardedClient, http: HttpMock, *, answered_401: bool = False
) -> RetryLaterError:
    """A call that needs a renewal within the wait: retry later, and no refresh sent.

    Returns:
        The exception, whose ``retry_after`` is the wait left.
    """
    http.reset()
    if answered_401:
        http.get(SAMPLE_URL, status=401, json=REFUSED)
    with pytest.raises(RetryLaterError) as excinfo:
        client.fetch_sample()
    assert requests_sent(http) == ([SAMPLE_GET] if answered_401 else [])
    assert excinfo.value.status is None
    return excinfo.value


# A Retry-After too large for a float holds the session hook's renewals of the pair for the
# cap, unless the public refresh or a login sends the refresh first


@pytest.mark.parametrize("escape", ["refresh_token", "login"])
def test_a_huge_retry_after_holds_the_hook_s_renewals_until_refresh_token_or_login_renews(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    escape: str,
) -> None:
    # GIVEN a session past the age, its token 30 seconds outside renewal's margin, whose
    # refresh is answered 429 asking for a wait that reads as infinite
    lifetime = AGE + 1 + RENEW_MARGIN_SECONDS + 30
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now(), lifetime))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, status=429, headers={"Retry-After": "9" * 400}, json=REFUSED)
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]

    # WHEN a call is made just outside renewal's margin of expiry, THEN it sends no refresh
    harness_run.clock.sleep(29)
    assert_held_call_sends_no_refresh(logged_out_client, http)

    # AND a call within the margin raises retry-later, sending nothing, for the rest of the cap
    harness_run.clock.sleep(1)
    error = assert_held_call_raises_retry_later(logged_out_client, http)
    assert error.retry_after == MAX_RENEWAL_HOLD_SECONDS - 30

    # AND the public refresh, or a login whose stored check is refused, sends the refresh
    http.reset()
    http.post(TOKEN_URL, json=refresh_answer())
    if escape == "refresh_token":
        logged_out_client.refresh_token()
        assert requests_sent(http) == [TOKEN_POST]
    else:
        support.refuse_check(http)
        logged_out_client.login()
        assert requests_sent(http) == [CHECK, TOKEN_POST]

    # AND the next call goes out with the new token: the new pair ended the hold
    http.reset()
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [SAMPLE_GET]
    assert authorizations(http) == [NEW_AUTHORIZATION]


# The wait holds the session hook's renewals of the pair: a token near expiry within it raises
# retry-later


def test_a_token_that_nears_expiry_within_the_wait_raises_retry_later_until_the_wait_ends(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a keep-alive renewal answered 429, its token 30 seconds outside renewal's margin
    lifetime = AGE + 1 + RENEW_MARGIN_SECONDS + 30
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now(), lifetime))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, status=429, json=REFUSED)
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]

    # WHEN a call is made within the wait, once the token is within the margin
    assert KEEP_ALIVE_RETRY_SECONDS > 30
    harness_run.clock.sleep(30)

    # THEN it raises retry-later with the wait left, sending nothing
    error = assert_held_call_raises_retry_later(logged_out_client, http)
    assert error.retry_after == KEEP_ALIVE_RETRY_SECONDS - 30

    # AND the first call after the wait renews the pair first
    harness_run.clock.sleep(KEEP_ALIVE_RETRY_SECONDS - 30)
    assert_call_renews_the_pair(logged_out_client, http, PLANTED_REFRESH_TOKEN)


@pytest.mark.parametrize("status", [429, 503])
def test_a_401_within_the_wait_raises_retry_later_and_sends_no_refresh(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    status: int,
) -> None:
    # GIVEN a keep-alive renewal answered ``status``, the call going ahead with the old token
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, status=status, json=REFUSED)
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER

    # WHEN a call within the wait is answered 401
    harness_run.clock.sleep(10)
    error = assert_held_call_raises_retry_later(logged_out_client, http, answered_401=True)

    # THEN it raises retry-later with the wait left, the refresh not sent
    assert error.retry_after == KEEP_ALIVE_RETRY_SECONDS - 10


# A keep-alive refresh that never connected holds off the keep-alive only


@pytest.mark.parametrize("failure", [error for error, _ in NOT_CONNECTED], ids=NOT_CONNECTED_IDS)
def test_a_401_after_a_keep_alive_refresh_that_never_connected_renews(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    failure: httpx2.TransportError,
) -> None:
    # GIVEN a keep-alive renewal whose connection was never made, the call going ahead
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, body=failure)
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER

    # WHEN a call within the keep-alive's wait is answered 401
    http.reset()
    http.get(SAMPLE_URL, status=401, json=REFUSED)
    http.post(TOKEN_URL, json=refresh_answer())
    answer_sample(http)

    # THEN it renews the pair and is sent again with the new token
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [SAMPLE_GET, TOKEN_POST, SAMPLE_GET]
    assert authorizations(http) == [OLD_AUTHORIZATION, NEW_AUTHORIZATION]


# A sharer's pair the client adopts ends the wait, which held only the pair that failed


def test_a_sharers_pair_adopted_within_the_wait_gets_the_keep_alive(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a keep-alive renewal answered 429 with a Retry-After longer than twice the age
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, status=429, headers={"Retry-After": str(3 * AGE)}, json=REFUSED)
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER

    # AND a sharer's pair saved to the file, which the client adopts on a 401 within the wait
    shared = replace(
        aged(harness_run.clock.now()),
        access_token=OTHER_ACCESS_TOKEN,
        refresh_token=OTHER_REFRESH_TOKEN,
    )
    support.write_session_file(session_file, shared)
    http.reset()
    http.get(SAMPLE_URL, status=401, json=REFUSED)
    answer_sample(http)
    assert logged_out_client.fetch_sample() == SAMPLE_ANSWER
    assert requests_sent(http) == [SAMPLE_GET, SAMPLE_GET]
    assert authorizations(http) == [OLD_AUTHORIZATION, OTHER_AUTHORIZATION]
    assert current(harness_run).record == shared

    # WHEN the adopted pair is past the age, still within the wait
    harness_run.clock.sleep(AGE + 1)

    # THEN the keep-alive renews it
    assert_call_renews_the_pair(logged_out_client, http, OTHER_REFRESH_TOKEN)


# The same failures raise when the token is near expiry, the call not sent


@pytest.mark.parametrize(("reply", "kind", "raised"), PAIR_KEPT, ids=PAIR_KEPT_IDS)
def test_a_renewal_that_left_the_pair_raises_when_the_token_is_near_expiry(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    reply: dict[str, Any],
    kind: str,
    raised: type[Exception],
) -> None:
    # GIVEN a session past the age whose token is also within renewal's margin of expiry
    issued_at = harness_run.clock.now()
    log_in_from_file(logged_out_client, http, session_file, aged(issued_at, expires_in=AGE + 30))
    before, file_bytes = current(harness_run), session_file.read_bytes()
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, **reply)
    answer_sample(http)

    with pytest.raises(raised):
        logged_out_client.fetch_sample()

    assert requests_sent(http) == [TOKEN_POST]
    assert current(harness_run) == before
    assert session_file.read_bytes() == file_bytes


@pytest.mark.parametrize(("reply", "kind", "raised"), PAIR_KEPT, ids=PAIR_KEPT_IDS)
def test_a_keep_alive_renewal_of_an_adopted_pair_near_expiry_raises(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    reply: dict[str, Any],
    kind: str,
    raised: type[Exception],
) -> None:
    # GIVEN a session past the age, not near expiry, and a sharer's pair in the file that is
    # past the age and near expiry
    issued_at = harness_run.clock.now()
    log_in_from_file(logged_out_client, http, session_file, aged(issued_at))
    shared = replace(
        aged(issued_at, expires_in=AGE + 30),
        access_token=OTHER_ACCESS_TOKEN,
        refresh_token=OTHER_REFRESH_TOKEN,
    )
    support.write_session_file(session_file, shared)
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, **reply)
    answer_sample(http)

    # WHEN a guarded call adopts that pair and its renewal fails leaving it, THEN the call raises
    with pytest.raises(raised):
        logged_out_client.fetch_sample()

    assert requests_sent(http) == [TOKEN_POST]
    assert sent(http.calls[0])[2]["refresh_token"] == OTHER_REFRESH_TOKEN
    assert current(harness_run).record == shared


# refresh_token() on a session older than the age sends one request


def test_refresh_token_on_a_session_older_than_the_age_sends_one_refresh_and_no_keep_alive(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a session older than the age, not expired
    log_in_from_file(logged_out_client, http, session_file, aged(harness_run.clock.now()))
    harness_run.clock.sleep(AGE + 1)
    http.post(TOKEN_URL, json=refresh_answer())
    answer_sample(http)

    # WHEN refresh_token() is called, then a guarded call
    assert logged_out_client.refresh_token() is None
    assert requests_sent(http) == [TOKEN_POST]
    logged_out_client.fetch_sample()

    # THEN exactly one refresh in all: the call after it sends only its own request
    assert requests_sent(http) == [TOKEN_POST, SAMPLE_GET]
    assert authorizations(http) == [NEW_AUTHORIZATION]


# A token login records no issue time, in memory or in its file


def test_a_token_login_records_no_issue_time(
    harness_run: HarnessRun, logged_out_client: GuardedClient, session_file: Path
) -> None:
    log_in_from_tokens(logged_out_client)

    assert current(harness_run).record.issued_at is None
    assert "issued_at" not in json.loads(session_file.read_text(encoding="utf-8"))


# The same keyword-only parameter and default on both constructors


def test_both_constructors_take_keep_alive_age_keyword_only_with_one_default() -> None:
    parameters = [
        inspect.signature(cls).parameters["keep_alive_age"]
        for cls in (greenrobin_stocks.Client, greenrobin_stocks.AsyncClient)
    ]

    assert {parameter.kind for parameter in parameters} == {inspect.Parameter.KEYWORD_ONLY}
    assert parameters[0].default == parameters[1].default == DEFAULT_AGE
    for cls in (greenrobin_stocks.Client, greenrobin_stocks.AsyncClient):
        assert_follows_convention(cls.__init__)


# CLIENT_DOC states the default the constructors take, as the lifetime a login asks for, and None


def test_client_doc_states_the_default_as_the_asked_lifetime_and_none_to_turn_it_off() -> None:
    clients = (greenrobin_stocks.Client, greenrobin_stocks.AsyncClient)
    (default,) = {inspect.signature(cls).parameters["keep_alive_age"].default for cls in clients}
    (expires_in,) = {inspect.signature(cls).parameters["expires_in"].default for cls in clients}
    text = " ".join(CLIENT_DOC.split())

    assert default == expires_in
    assert (
        f"Its default, ``{default}`` ({default / 3600:g} hours), is the token lifetime a login "
        "asks for by default; Robinhood doesn't say how long a session lasts."
    ) in text
    assert "``None`` turns the keep-alive off" in CLIENT_DOC
    assert "``ValueError``" in CLIENT_DOC
    assert "``TypeError``" in CLIENT_DOC
    for cls in clients:
        assert CLIENT_DOC in (cls.__doc__ or "")
