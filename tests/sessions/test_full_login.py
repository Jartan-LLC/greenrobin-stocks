"""The full login on both clients: app approval, SMS, re-login waits, failures, the commit.

Each case runs ``login`` through the harness on a client that has not logged in, on the
suite mock and the run's fake clock, so no wait sleeps; the prompts are answered by the
test. Sessions go to a temporary directory through ``session_path``. Every credential is
synthetic (``support``).
"""

import asyncio
import inspect
import json
import logging
import math
import re
import threading
from pathlib import Path
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    GreenrobinStocksError,
    LoginKind,
    LoginRequiredError,
    LoginState,
    RequestRefusedError,
    UnexpectedResponseError,
    VerificationTimeoutError,
)
from greenrobin_stocks._request import NO_SESSION_HOOK, RequestSettings
from greenrobin_stocks._sessions import login as login_module
from greenrobin_stocks._sessions import verification
from greenrobin_stocks._sessions.state import SessionState
from tests.conftest import HttpMock, sent
from tests.harness import HarnessRun, build_client
from tests.sessions import support
from tests.sessions.support import (
    GUARDED_URL,
    INQUIRIES_URL,
    PENDING,
    PLANTED_ACCESS_TOKEN,
    PLANTED_DEVICE_TOKEN,
    PLANTED_GR_TOKEN,
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    PLANTED_SMS_CODE,
    PROMPT_STATUS_URL,
    SMS_RESPOND_URL,
    TOKEN_URL,
    USERNAME,
    GuardedClient,
    YieldingClock,
    token_answer,
    workflow_refusal,
)

pytestmark = pytest.mark.unit

LOGGER = "greenrobin_stocks._sessions.login"
FIRST_ACCESS_TOKEN = "acc-First1"  # noqa: S105 -- synthetic
CALLER_AUTHORIZATION = "Bearer acc-Caller5"
DEVICE_TOKEN_LAYOUT = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    return tmp_path / "sessions"


@pytest.fixture
def settings() -> dict[str, Any]:
    """Constructor settings beside ``session_path``; a case parametrizes it to change them."""
    return {}


@pytest.fixture
def harness_clients(
    session_dir: Path, settings: dict[str, Any]
) -> tuple[type[Client], type[AsyncClient]]:
    return support.clients_with(session_path=session_dir, **settings)


@pytest.fixture
def session_file(session_dir: Path) -> Path:
    return session_dir / "robinhood.session.json"


def token_posts(http: HttpMock) -> list[Any]:
    """The bodies of every login request sent, in order."""
    return [sent(call)[2] for call in http.calls if str(call.request.url) == TOKEN_URL]


def assert_logged_out(client: GuardedClient, http: HttpMock) -> None:
    """The login state reads logged out and a guarded call raises, sending nothing."""
    assert client.get_login_state() == LoginState(logged_in=False, kind=None, session_file=None)
    count = len(http.calls)
    with pytest.raises(LoginRequiredError):
        client.get_guarded()
    assert len(http.calls) == count


def current_record(run: HarnessRun) -> Any:
    session = run.client._state.get(SessionState).current
    assert session is not None
    return session.record


def stored(session_file: Path) -> dict[str, Any]:
    return json.loads(session_file.read_bytes())


# App approval, polling stops at approval, then the re-login


def test_a_login_by_app_approval_logs_in_by_full_login_naming_its_file(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    # GIVEN a 403 with a workflow, an app prompt answering "not yet" then approved, tokens
    support.register_verified_login(http, support.register_approval_flow)

    # WHEN the caller logs in with a username and a password
    result = logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # THEN the approval is read twice, nothing polls it after, and the login completes
    urls = [str(call.request.url) for call in http.calls]
    statuses = [i for i, url in enumerate(urls) if url == PROMPT_STATUS_URL]
    assert len(statuses) == 2
    assert urls[statuses[-1] + 1 :] == [INQUIRIES_URL, TOKEN_URL]
    assert result is None
    assert logged_out_client.get_login_state() == LoginState(
        logged_in=True, kind=LoginKind.FULL, session_file=session_file
    )
    assert stored(session_file)["access_token"] == PLANTED_ACCESS_TOKEN


def test_tokens_on_the_first_answer_send_no_verification_request(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    http.post(TOKEN_URL, json=token_answer())

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert [sent(call)[:2] for call in http.calls] == [("POST", TOKEN_URL)]
    assert logged_out_client.get_login_state().logged_in


# force_sms, the code prompt, the re-login


def test_force_sms_asks_for_the_code_and_logs_in(
    logged_out_client: GuardedClient, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    support.register_verified_login(http, support.register_sms_flow)
    asked = support.answer_prompts(monkeypatch)

    logged_out_client.login(USERNAME, PLANTED_PASSWORD, force_sms=True)

    assert token_posts(http)[0]["challenge_type"] == "sms"
    assert len(asked) == 1
    assert "sms" in asked[0]
    codes = [sent(c)[2] for c in http.calls if str(c.request.url) == SMS_RESPOND_URL]
    assert codes == [{"response": PLANTED_SMS_CODE}]
    assert logged_out_client.get_login_state().kind is LoginKind.FULL


# A guarded call carries the login's authorization


def test_a_guarded_call_after_the_login_carries_its_authorization(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    http.post(TOKEN_URL, json=token_answer())
    http.get(GUARDED_URL, json={"ok": True})

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)
    assert logged_out_client.get_guarded() == {"ok": True}

    assert http.calls[-1].request.headers["Authorization"] == f"Bearer {PLANTED_ACCESS_TOKEN}"


# The login request carries no Authorization, not even the httpx2 client's default one


def test_the_login_request_carries_no_authorization_from_the_httpx2_clients_defaults(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock
) -> None:
    # GIVEN an httpx2 client whose default headers hold an Authorization
    harness_run.client._state.http.headers["Authorization"] = CALLER_AUTHORIZATION
    http.post(TOKEN_URL, json=token_answer())
    http.get(GUARDED_URL, json={"ok": True})

    # WHEN the caller logs in, then makes a guarded call
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)
    logged_out_client.get_guarded()

    # THEN the login request carries none, and the guarded call carries the login's
    login_post, guarded = (call.request for call in http.calls)
    assert "Authorization" not in login_post.headers
    assert guarded.headers["Authorization"] == f"Bearer {PLANTED_ACCESS_TOKEN}"


# The re-login waits


def test_still_processing_re_logins_wait_3_2_and_4_s(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock
) -> None:
    http.post(TOKEN_URL, status=403, json=workflow_refusal())
    support.register_approval_flow(http)
    http.post(TOKEN_URL, status=403, json=workflow_refusal())
    http.post(TOKEN_URL, status=403, json=workflow_refusal())
    http.post(TOKEN_URL, json=token_answer())

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert harness_run.clock.waits[-3:] == [3, 2, 4]
    assert len(token_posts(http)) == 4
    assert logged_out_client.get_login_state().logged_in


def test_a_third_still_processing_raises_naming_the_re_login(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
) -> None:
    http.post(TOKEN_URL, status=403, json=workflow_refusal())
    support.register_approval_flow(http)
    http.post(TOKEN_URL, status=403, json=workflow_refusal())

    with pytest.raises(VerificationTimeoutError) as excinfo:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert excinfo.value.step == "re-login"
    assert isinstance(excinfo.value, GreenrobinStocksError)
    assert excinfo.value.__context__ is None
    assert harness_run.clock.waits[-3:] == [3, 2, 4]
    assert len(token_posts(http)) == 4
    assert sent(http.calls[-1])[:2] == ("POST", TOKEN_URL)
    assert not session_file.exists()
    assert_logged_out(logged_out_client, http)


@pytest.mark.parametrize(
    "refusal",
    [workflow_refusal("workflow_status_denied"), {"detail": "synthetic"}],
    ids=["other-workflow-status", "no-workflow"],
)
def test_another_refusal_of_the_re_login_raises_it(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, refusal: Any
) -> None:
    http.post(TOKEN_URL, status=403, json=workflow_refusal())
    support.register_approval_flow(http)
    http.post(TOKEN_URL, status=403, json=refusal)

    with pytest.raises(RequestRefusedError) as excinfo:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert (excinfo.value.status, excinfo.value.body) == (403, refusal)
    assert len(token_posts(http)) == 2
    assert not session_file.exists()
    assert_logged_out(logged_out_client, http)


# A verification wait running out


def test_a_verification_timeout_leaves_the_client_logged_out_with_no_file(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    http.post(TOKEN_URL, status=403, json=workflow_refusal())
    support.register_approval_flow(http, completion=PENDING)

    with pytest.raises(VerificationTimeoutError) as excinfo:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert excinfo.value.step == "workflow completion"
    assert sent(http.calls[-1])[:2] == ("POST", INQUIRIES_URL)
    assert len(token_posts(http)) == 1
    assert not session_file.exists()
    assert_logged_out(logged_out_client, http)


# The AsyncClient's loop runs during the prompts


def test_the_event_loop_runs_during_the_username_and_password_prompts(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    http.post(TOKEN_URL, json=token_answer())
    asked: list[threading.Event] = [threading.Event(), threading.Event()]
    released: list[threading.Event] = [threading.Event(), threading.Event()]
    outcome: list[bool] = []

    def prompt(index: int, value: str) -> str:
        asked[index].set()
        outcome.append(released[index].wait(timeout=5))
        return value

    monkeypatch.setattr("builtins.input", lambda _prompt="": prompt(0, USERNAME))
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": prompt(1, PLANTED_PASSWORD))
    _, async_cls = support.clients_with(session_path=tmp_path)
    client = build_client(async_cls, handler=http.handle, logged_in=False, clock=YieldingClock())

    async def main() -> None:
        async def release() -> None:
            # Off the loop, so this coroutine is resumed only if the loop runs.
            for index in range(2):
                await asyncio.to_thread(asked[index].wait, 5)
                released[index].set()

        task = asyncio.create_task(release())
        await client.login()
        await task
        await client.close()

    asyncio.run(asyncio.wait_for(main(), timeout=10))

    assert outcome == [True, True]
    assert token_posts(http)[0]["username"] == USERNAME


# Every login request goes through the client's request path


def test_every_login_request_carries_the_user_agent_and_a_finite_timeout(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock
) -> None:
    support.register_verified_login(http, support.register_approval_flow)

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # The harness builds the client on a caller's httpx2 client, whose transport is the mock.
    assert harness_run.client._state.owns_http is False
    assert len(token_posts(http)) == 2
    for call in http.calls:
        assert call.request.headers["User-Agent"].startswith("greenrobin-stocks")
        timeouts = call.request.extensions["timeout"]
        assert timeouts
        assert all(value is not None and math.isfinite(value) for value in timeouts.values())


# A refusal or a failed request ends the login


def test_a_refused_login_raises_with_status_and_body_and_asks_for_nothing(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    http.post(TOKEN_URL, status=400, json={"detail": "synthetic bad credentials"})

    with pytest.raises(RequestRefusedError) as excinfo:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert excinfo.value.status == 400
    assert excinfo.value.body == {"detail": "synthetic bad credentials"}
    assert len(http.calls) == 1
    assert not session_file.exists()
    assert_logged_out(logged_out_client, http)


@pytest.mark.parametrize(
    "answer",
    [{"detail": "synthetic"}, {"verification_workflow": {"id": ""}}],
    ids=["none", "empty"],
)
def test_a_403_without_a_workflow_id_raises_the_refusal(
    logged_out_client: GuardedClient, http: HttpMock, answer: Any
) -> None:
    http.post(TOKEN_URL, status=403, json=answer)

    with pytest.raises(RequestRefusedError) as excinfo:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert (excinfo.value.status, excinfo.value.body) == (403, answer)
    assert len(http.calls) == 1


def test_a_failed_approval_poll_ends_the_login(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    http.post(TOKEN_URL, status=403, json=workflow_refusal())
    http.post(support.MACHINE_URL, json=support.machine_answer())
    http.get(INQUIRIES_URL, json=support.challenge_answer("prompt", "issued"))
    http.get(PROMPT_STATUS_URL, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as excinfo:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert excinfo.value.status == 500
    assert sent(http.calls[-1])[:2] == ("GET", PROMPT_STATUS_URL)
    assert not session_file.exists()
    assert_logged_out(logged_out_client, http)


def test_a_transport_failure_of_the_re_login_ends_the_login(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    http.post(TOKEN_URL, status=403, json=workflow_refusal())
    support.register_approval_flow(http)
    http.post(TOKEN_URL, body=httpx2.ConnectError("synthetic"))

    with pytest.raises(ConnectionFailedError):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert len(token_posts(http)) == 2
    assert not session_file.exists()
    assert_logged_out(logged_out_client, http)


@pytest.mark.parametrize(
    ("answer", "field"),
    [
        ({"refresh_token": PLANTED_REFRESH_TOKEN, "token_type": "Bearer"}, "access_token"),
        ({"access_token": PLANTED_ACCESS_TOKEN, "token_type": ""}, "token_type"),
    ],
    ids=["no-access-token", "empty-token-type"],
)
def test_a_token_answer_without_a_needed_field_raises_naming_it(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, answer: Any, field: str
) -> None:
    http.post(TOKEN_URL, json=answer)

    with pytest.raises(UnexpectedResponseError) as excinfo:
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # The URL is redacted: ``oauth2`` holds a digit.
    redacted = "https://api.robinhood.com/{id}/token/"
    assert str(excinfo.value) == f"Unexpected answer: POST {redacted}, status 200: no {field}"
    assert excinfo.value.body is None
    assert excinfo.value.__context__ is None
    assert not session_file.exists()
    assert_logged_out(logged_out_client, http)


# The prompts and the login body


def test_a_login_without_credentials_asks_for_them_and_sends_them(
    logged_out_client: GuardedClient, http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    http.post(TOKEN_URL, json=token_answer())
    asked = support.answer_prompts(monkeypatch)

    logged_out_client.login()

    assert asked == ["Robinhood username: ", "Robinhood password: "]
    body = token_posts(http)[0]
    assert (body["username"], body["password"]) == (USERNAME, PLANTED_PASSWORD)


@pytest.mark.parametrize("settings", [{"expires_in": 3600, "scope": "synthetic-scope"}])
def test_the_login_body_carries_the_options_and_the_constructor_settings(
    logged_out_client: GuardedClient, http: HttpMock, caplog: pytest.LogCaptureFixture
) -> None:
    http.post(TOKEN_URL, json=token_answer())

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD, gr_token=PLANTED_GR_TOKEN)

    body = token_posts(http)[0]
    assert body["gr_token"] == PLANTED_GR_TOKEN
    assert (body["expires_in"], body["scope"]) == (3600, "synthetic-scope")
    assert "challenge_type" not in body
    assert body["grant_type"] == "password"
    assert body["client_id"] == "c82SH0WZOsabOXGP2sxqcj34FxkvfnWRZBKlBjFS"
    assert DEVICE_TOKEN_LAYOUT.match(body["device_token"])
    assert not [r for r in caplog.records if r.name == LOGGER]


def test_a_login_without_a_captcha_token_warns_and_continues(
    logged_out_client: GuardedClient, http: HttpMock, caplog: pytest.LogCaptureFixture
) -> None:
    http.post(TOKEN_URL, json=token_answer())

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    body = token_posts(http)[0]
    assert "gr_token" not in body
    assert (body["expires_in"], body["scope"]) == (86400, "internal")
    warnings = [r for r in caplog.records if r.name == LOGGER]
    assert [(r.levelno, r.getMessage()) for r in warnings] == [
        (logging.WARNING, "No CAPTCHA token given: Robinhood may refuse the login")
    ]
    assert logged_out_client.get_login_state().logged_in


def test_each_login_call_has_its_own_request_id_kept_on_its_re_logins(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    support.register_verified_login(http, support.register_approval_flow)
    # The second login's stored session can't be refreshed, so it is a full login too.
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})
    http.post(TOKEN_URL, json=token_answer())
    support.refuse_check(http)

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    ids = [body["request_id"] for body in token_posts(http) if body["grant_type"] == "password"]
    assert len(ids) == 3
    assert ids[0] == ids[1] != ids[2]


# No mfa_code


def test_no_login_takes_mfa_code_and_passing_it_sends_nothing(
    logged_out_client: GuardedClient, http: HttpMock
) -> None:
    for cls in (Client, AsyncClient):
        assert "mfa_code" not in inspect.signature(cls.login).parameters

    with pytest.raises(TypeError, match="mfa_code"):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD, mfa_code="1")  # pyright: ignore[reportCallIssue] -- the removed parameter is the test

    assert http.calls == []
    support.register_verified_login(http, support.register_approval_flow)
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)
    assert all("mfa_code" not in (sent(call)[2] or {}) for call in http.calls)


# Two clients of one kind are independent


def test_a_login_leaves_another_client_of_its_kind_logged_out(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, tmp_path: Path
) -> None:
    http.post(TOKEN_URL, json=token_answer())
    other_http = HttpMock()
    sync_cls, async_cls = support.clients_with(session_path=tmp_path / "other")
    cls = sync_cls if harness_run.kind == "Client" else async_cls
    other = build_client(cls, handler=other_http.handle, logged_in=False)

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    assert support.call(other, "get_login_state") == LoginState(
        logged_in=False, kind=None, session_file=None
    )
    with pytest.raises(LoginRequiredError):
        support.call(other, "get_guarded")
    assert other_http.calls == []
    assert "Authorization" not in other._state.headers()


# The signatures


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_login_methods_have_the_convention_s_signatures(cls: type[Any]) -> None:
    login = inspect.signature(cls.login)
    kinds = {name: p.kind for name, p in login.parameters.items() if name != "self"}
    assert kinds == {
        "username": inspect.Parameter.POSITIONAL_OR_KEYWORD,
        "password": inspect.Parameter.POSITIONAL_OR_KEYWORD,
        "gr_token": inspect.Parameter.KEYWORD_ONLY,
        "force_sms": inspect.Parameter.KEYWORD_ONLY,
    }
    assert [p.default for p in login.parameters.values()][1:] == [None, None, None, False]
    for name in ("login", "logout", "get_login_state"):
        method = getattr(cls, name)
        assert inspect.iscoroutinefunction(method) is (cls is AsyncClient)
    assert inspect.signature(cls.login, eval_str=True).return_annotation is None
    assert inspect.signature(cls.logout, eval_str=True).return_annotation is None
    assert inspect.signature(cls.get_login_state, eval_str=True).return_annotation is LoginState


def test_no_public_device_token_function() -> None:
    assert not hasattr(Client, "generate_device_token")
    assert not hasattr(AsyncClient, "generate_device_token")
    assert "generate_device_token" not in vars(greenrobin_stocks)


# Login state and the session hook


def test_a_client_the_harness_marks_logged_in_reads_logged_in_with_no_kind_or_file(
    client: GuardedClient,
) -> None:
    assert client.get_login_state() == LoginState(logged_in=True, kind=None, session_file=None)


def test_a_login_installs_the_session_hook_and_logout_restores_the_default(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock
) -> None:
    http.post(TOKEN_URL, json=token_answer())
    request_settings = harness_run.client._state.get(RequestSettings)
    assert request_settings.session_hook is NO_SESSION_HOOK

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)
    assert isinstance(request_settings.session_hook, login_module.SessionHookImpl)

    logged_out_client.logout()
    assert request_settings.session_hook is NO_SESSION_HOOK


def test_a_login_on_a_logged_in_client_ends_the_first_login_before_the_second(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock
) -> None:
    http.post(TOKEN_URL, json=token_answer())
    http.post(TOKEN_URL, status=400, json={"detail": "synthetic"})
    support.refuse_check(http)
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    with pytest.raises(RequestRefusedError):
        logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    state = harness_run.client._state
    assert "Authorization" not in state.headers()
    assert state.get(SessionState).current is None
    assert state.get(RequestSettings).session_hook is NO_SESSION_HOOK
    assert_logged_out(logged_out_client, http)


# A stored session with no access token goes to the refused point: when its refresh is
# refused, a full login with its device token. A file with an access token is checked first
# (test_stored_session_login.py); the refresh itself is test_refresh_grant.py's.


def write_session(session_file: Path, content: dict[str, Any]) -> None:
    session_file.parent.mkdir(parents=True, exist_ok=True)
    session_file.write_text(json.dumps(content), encoding="utf-8")


@pytest.mark.parametrize(
    "content",
    [
        {
            "token_type": "Bearer",
            "refresh_token": "ref-Old1x",
            "device_token": PLANTED_DEVICE_TOKEN,
            "username": USERNAME,
        },
    ],
    ids=["refresh-only-file"],
)
def test_a_usable_stored_session_runs_the_full_login_with_its_device_token(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path, content: Any
) -> None:
    write_session(session_file, content)
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})
    support.register_verified_login(http, support.register_approval_flow)

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    # No check request: the login's own requests only, the file's device token in each body.
    assert all(str(call.request.url) != GUARDED_URL for call in http.calls)
    assert [
        call.request.method for call in http.calls if "positions" in str(call.request.url)
    ] == []
    logins = [body for body in token_posts(http) if body["grant_type"] == "password"]
    assert [body["device_token"] for body in logins] == [PLANTED_DEVICE_TOKEN] * 2
    assert sent(http.calls[2])[2]["device_id"] == PLANTED_DEVICE_TOKEN
    saved = stored(session_file)
    assert (saved["access_token"], saved["refresh_token"], saved["device_token"]) == (
        PLANTED_ACCESS_TOKEN,
        PLANTED_REFRESH_TOKEN,
        PLANTED_DEVICE_TOKEN,
    )
    assert logged_out_client.get_login_state().kind is LoginKind.FULL


def test_a_file_written_by_a_full_login_is_reused_for_its_device_token(
    logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    http.post(TOKEN_URL, json=token_answer(access_token=FIRST_ACCESS_TOKEN))
    logged_out_client.login(USERNAME, PLANTED_PASSWORD)
    first_device = stored(session_file)["device_token"]
    support.refuse_check(http)
    # The stored session's refresh is refused, so the second login is a full one.
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})
    http.post(TOKEN_URL, json=token_answer())

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    logins = [body for body in token_posts(http) if body["grant_type"] == "password"]
    assert [body["device_token"] for body in logins] == [first_device] * 2
    assert stored(session_file)["access_token"] == PLANTED_ACCESS_TOKEN


# The committed record


def test_the_committed_record_holds_the_clock_s_time_and_the_answer_s_lifetime(
    harness_run: HarnessRun, logged_out_client: GuardedClient, http: HttpMock, session_file: Path
) -> None:
    support.register_verified_login(http, support.register_approval_flow)

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    record = current_record(harness_run)
    assert record.issued_at == harness_run.clock.now()
    assert record.issued_at > 1_700_000_000.0
    assert (record.expires_in, record.scope) == (734000, "internal")
    assert (record.access_token, record.refresh_token) == (
        PLANTED_ACCESS_TOKEN,
        PLANTED_REFRESH_TOKEN,
    )
    saved = stored(session_file)
    assert (saved["issued_at"], saved["expires_in"], saved["scope"]) == (
        record.issued_at,
        734000,
        "internal",
    )


@pytest.mark.parametrize(
    "answer",
    [
        token_answer(expires_in=None, scope=None),
        {**token_answer(), "expires_in": "734000", "scope": 7},
        {**token_answer(), "expires_in": True, "scope": ""},
        {**token_answer(scope=None), "expires_in": 10**400},
    ],
    ids=["absent", "wrong-types", "bool-and-empty", "lifetime-too-large-for-a-float"],
)
def test_a_token_answer_without_a_lifetime_or_scope_commits_them_absent(
    harness_run: HarnessRun,
    logged_out_client: GuardedClient,
    http: HttpMock,
    session_file: Path,
    answer: Any,
) -> None:
    http.post(TOKEN_URL, json=answer)

    logged_out_client.login(USERNAME, PLANTED_PASSWORD)

    record = current_record(harness_run)
    assert (record.expires_in, record.scope) == (None, None)
    assert record.issued_at == harness_run.clock.now()
    assert "expires_in" not in stored(session_file)
    assert "scope" not in stored(session_file)


# The login docstrings state the approval wait the verification uses


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_login_docstring_states_the_approval_wait(cls: type[Client | AsyncClient]) -> None:
    doc = " ".join((cls.login.__doc__ or "").split())

    assert f"within {verification.APPROVAL_SECONDS:g} seconds" in doc
