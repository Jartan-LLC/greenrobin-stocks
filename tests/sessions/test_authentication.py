"""``login`` and ``refresh_token`` against mocked endpoints, pinned as they behave today.

HOME is a temporary directory (root conftest), so ``~/.tokens`` is the test's own. The
verification loops run on a fake clock that advances when they sleep, so every wait
returns at once and the timeouts are reached by the loop's own arithmetic.
"""

import json
import logging
import os
import pickle
import re
import stat
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import responses

import greenrobin_stocks.globals as interim
from greenrobin_stocks import authentication, sessions
from greenrobin_stocks.globals import SESSION
from tests.conftest import API, UUID, posts, sent

pytestmark = pytest.mark.unit

TOKEN_URL = f"{API}/oauth2/token/"
POSITIONS_URL = f"{API}/positions/"
MACHINE_URL = f"{API}/pathfinder/user_machine/"
INQUIRIES_URL = f"{API}/pathfinder/inquiries/MACHINE1/user_view/"
CLIENT_ID = "c82SH0WZOsabOXGP2sxqcj34FxkvfnWRZBKlBjFS"
DEVICE_TOKEN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
TOKEN_REPLY = {
    "access_token": "ACCESS1",
    "token_type": "Bearer",
    "refresh_token": "REFRESH1",
    "expires_in": 86400,
    "scope": "internal",
}
STORED = {
    "token_type": "Bearer",
    "access_token": "STORED-ACCESS",
    "refresh_token": "STORED-REFRESH",
    "device_token": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
}


class Clock:
    """``time.time`` and ``time.sleep`` for the login loops: sleeping moves time on."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(authentication, "time", SimpleNamespace(time=fake.time, sleep=fake.sleep))
    return fake


@pytest.fixture
def no_prompts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Fail on any terminal prompt; tests that answer one replace ``input`` themselves."""
    asked: list[str] = []

    def refuse(prompt: str = "") -> str:
        asked.append(prompt)
        raise AssertionError(f"unexpected prompt: {prompt!r}")

    monkeypatch.setattr("builtins.input", refuse)
    monkeypatch.setattr(authentication.getpass, "getpass", refuse)
    return asked


def session_file() -> Path:
    return Path(os.environ["HOME"]) / ".tokens" / "robinhood.session.json"


def login_body(device_token: str) -> dict[str, Any]:
    return {
        "device_token": device_token,
        "client_id": CLIENT_ID,
        "create_read_only_secondary_token": True,
        "expires_in": 86400,
        "grant_type": "password",
        "scope": "internal",
        "token_request_path": "/login/",
        "username": "user@example.com",
        "password": "secret",
        "try_passkeys": False,
        "request_id": "<request_id>",
        "gr_key": "6Leq-w4qAAAAAEAT7gwYSJ21_sYIejmG73oR3fAO",
    }


def checked_login_body(body: dict[str, Any]) -> dict[str, Any]:
    """The token POST's body with its fresh ``request_id`` checked and replaced."""
    body = dict(body)
    assert UUID.match(body["request_id"]), body["request_id"]
    body["request_id"] = "<request_id>"
    return body


def test_stored_session_is_reused_without_a_token_request(
    http: responses.RequestsMock, clock: Clock, no_prompts: list[str]
):
    session_file().parent.mkdir()
    session_file().write_text(json.dumps(STORED))
    http.get(POSITIONS_URL, json={"results": [], "next": None})

    result = authentication.login("user@example.com", "secret")

    assert result == {
        "access_token": "STORED-ACCESS",
        "token_type": "Bearer",
        "expires_in": 86400,
        "scope": "internal",
        "detail": "logged in using authentication in robinhood.session.json",
        "backup_code": None,
        "refresh_token": "STORED-REFRESH",
    }
    assert posts(http) == []
    [call] = http.calls
    assert call.request.url == f"{POSITIONS_URL}?nonzero=true"
    assert call.request.headers["Authorization"] == "Bearer STORED-ACCESS"
    assert interim.LOGGED_IN is True


def test_rejected_stored_session_logs_in_again_with_the_stored_device_token(
    http: responses.RequestsMock, clock: Clock, no_prompts: list[str]
):
    session_file().parent.mkdir()
    session_file().write_text(json.dumps(STORED))
    http.get(POSITIONS_URL, status=401)
    http.post(TOKEN_URL, json=TOKEN_REPLY)

    result = authentication.login("user@example.com", "secret")

    assert result == TOKEN_REPLY
    [(method, url, body)] = posts(http)
    assert (method, url) == ("POST", TOKEN_URL)
    assert checked_login_body(body) == login_body(STORED["device_token"])
    assert json.loads(session_file().read_text()) == {
        "token_type": "Bearer",
        "access_token": "ACCESS1",
        "refresh_token": "REFRESH1",
        "device_token": STORED["device_token"],
    }


def test_fresh_login_stores_the_session(
    http: responses.RequestsMock, clock: Clock, no_prompts: list[str]
):
    http.post(TOKEN_URL, json=TOKEN_REPLY)

    result = authentication.login("user@example.com", "secret")

    assert result == TOKEN_REPLY
    [(method, url, body)] = posts(http)
    assert (method, url) == ("POST", TOKEN_URL)
    device_token = body["device_token"]
    assert DEVICE_TOKEN.match(device_token), device_token
    assert checked_login_body(body) == login_body(device_token)
    assert SESSION.headers["Authorization"] == "Bearer ACCESS1"
    assert interim.LOGGED_IN is True
    assert json.loads(session_file().read_text()) == {
        "token_type": "Bearer",
        "access_token": "ACCESS1",
        "refresh_token": "REFRESH1",
        "device_token": device_token,
    }
    assert clock.sleeps == []


def test_session_file_holds_the_session_as_json(
    http: responses.RequestsMock, clock: Clock, no_prompts: list[str]
):
    http.post(TOKEN_URL, json=TOKEN_REPLY)

    authentication.login("user@example.com", "secret")

    [(_, _, body)] = posts(http)
    assert session_file().read_text() == (
        '{"token_type": "Bearer", "access_token": "ACCESS1", "refresh_token": "REFRESH1", '
        f'"device_token": "{body["device_token"]}"}}'
    )


def test_session_file_is_readable_only_by_its_owner(
    http: responses.RequestsMock, clock: Clock, no_prompts: list[str]
):
    http.post(TOKEN_URL, json=TOKEN_REPLY)

    authentication.login("user@example.com", "secret")

    assert stat.S_IMODE(session_file().stat().st_mode) == 0o600


def test_a_pickled_session_is_ignored(
    http: responses.RequestsMock, clock: Clock, no_prompts: list[str]
):
    old_file = session_file().with_name("robinhood.pickle")
    old_file.parent.mkdir()
    old_file.write_bytes(pickle.dumps(STORED))
    http.post(TOKEN_URL, json=TOKEN_REPLY)

    assert authentication.login("user@example.com", "secret") == TOKEN_REPLY

    [(method, url, body)] = posts(http)
    assert (method, url) == ("POST", TOKEN_URL)
    assert DEVICE_TOKEN.match(body["device_token"]), body["device_token"]
    assert body["device_token"] != STORED["device_token"]
    assert old_file.read_bytes() == pickle.dumps(STORED)
    assert json.loads(session_file().read_text()) == {
        "token_type": "Bearer",
        "access_token": "ACCESS1",
        "refresh_token": "REFRESH1",
        "device_token": body["device_token"],
    }


@pytest.mark.parametrize(
    ("content", "logged"),
    [
        ("{not json", "Corrupted session file detected, removing and regenerating: "),
        (
            '{"access_token": "STORED-ACCESS"}',
            "Invalid session file format detected, removing and logging in normally...",
        ),
    ],
    ids=["corrupt", "incomplete"],
)
@pytest.mark.usefixtures("clock", "no_prompts")
def test_an_unusable_session_file_is_replaced_by_a_fresh_login(
    content: str, logged: str, http: responses.RequestsMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.INFO, logger="greenrobin_stocks")
    session_file().parent.mkdir()
    session_file().write_text(content)
    http.post(TOKEN_URL, json=TOKEN_REPLY)

    assert authentication.login("user@example.com", "secret") == TOKEN_REPLY

    [(method, url, body)] = posts(http)
    assert (method, url) == ("POST", TOKEN_URL)
    assert DEVICE_TOKEN.match(body["device_token"]), body["device_token"]
    assert any(record.getMessage().startswith(logged) for record in caplog.records)
    assert json.loads(session_file().read_text()) == {
        "token_type": "Bearer",
        "access_token": "ACCESS1",
        "refresh_token": "REFRESH1",
        "device_token": body["device_token"],
    }


def test_rejected_credentials_return_none(
    http: responses.RequestsMock, clock: Clock, no_prompts: list[str]
):
    http.post(TOKEN_URL, status=400, json={"detail": "Unable to log in with provided credentials."})

    assert authentication.login("user@example.com", "secret") is None
    assert interim.LOGGED_IN is False
    assert not session_file().exists()


def verification_required(http: responses.RequestsMock) -> None:
    """The first token POST asks for verification; the retry after it is answered."""
    http.post(
        TOKEN_URL,
        status=403,
        json={"verification_workflow": {"id": "WF1", "workflow_status": "pending"}},
    )
    http.post(TOKEN_URL, json=TOKEN_REPLY)
    http.post(MACHINE_URL, json={"id": "MACHINE1"})


def challenge(kind: str, status: str, challenge_id: str = "CH1") -> dict[str, Any]:
    return {"context": {"sheriff_challenge": {"type": kind, "status": status, "id": challenge_id}}}


def test_app_approval_completes_the_login(
    http: responses.RequestsMock, clock: Clock, no_prompts: list[str]
):
    verification_required(http)
    http.get(INQUIRIES_URL, json=challenge("prompt", "issued"))
    http.get(INQUIRIES_URL, json=challenge("prompt", "validated"))
    http.get(f"{API}/push/CH1/get_prompts_status/", json={"challenge_status": "validated"})
    http.post(INQUIRIES_URL, json={"type_context": {"result": "workflow_status_approved"}})

    result = authentication.login("user@example.com", "secret")

    assert result == TOKEN_REPLY
    requests_sent = [(m, u) for m, u, _ in (sent(c) for c in http.calls)]
    assert requests_sent == [
        ("POST", TOKEN_URL),
        ("POST", MACHINE_URL),
        ("GET", INQUIRIES_URL),
        ("GET", f"{API}/push/CH1/get_prompts_status/"),
        ("GET", INQUIRIES_URL),
        ("GET", f"{API}/push/CH1/get_prompts_status/"),
        ("POST", INQUIRIES_URL),
        ("POST", TOKEN_URL),
    ]
    sent_posts = posts(http)
    device_token = sent_posts[0][2]["device_token"]
    assert sent_posts[1][2] == {
        "device_id": device_token,
        "flow": "suv",
        "input": {"workflow_id": "WF1"},
    }
    assert sent_posts[2][2] == {"sequence": 0, "user_input": {"status": "continue"}}
    assert checked_login_body(sent_posts[3][2]) == login_body(device_token)
    assert clock.sleeps == [5, 15, 5, 15, 3]
    assert SESSION.headers["Authorization"] == "Bearer ACCESS1"


def test_app_approval_timeout_falls_back_to_an_sms_code(
    http: responses.RequestsMock,
    clock: Clock,
    no_prompts: list[str],
    monkeypatch: pytest.MonkeyPatch,
):
    verification_required(http)
    http.get(INQUIRIES_URL, json=challenge("prompt", "issued"))
    http.get(f"{API}/push/CH1/get_prompts_status/", json={"challenge_status": "issued"})
    http.post(INQUIRIES_URL, json=challenge("sms", "issued", "CH2"))
    http.post(f"{API}/challenge/CH2/respond/", json={"status": "validated"})
    http.post(INQUIRIES_URL, json={"type_context": {"result": "workflow_status_approved"}})
    asked: list[str] = []
    monkeypatch.setattr("builtins.input", lambda prompt="": asked.append(prompt) or "123456")

    result = authentication.login("user@example.com", "secret")

    assert result == TOKEN_REPLY
    assert asked == ["Enter the sms verification code sent to your device: "]
    prompt_polls = [
        c for c in http.calls if c.request.url and c.request.url.endswith("/get_prompts_status/")
    ]
    assert len(prompt_polls) == 8  # every 15 s until 120 s have passed since the first
    sent_posts = posts(http)
    assert [(m, u) for m, u, _ in sent_posts] == [
        ("POST", TOKEN_URL),
        ("POST", MACHINE_URL),
        ("POST", INQUIRIES_URL),
        ("POST", f"{API}/challenge/CH2/respond/"),
        ("POST", INQUIRIES_URL),
        ("POST", TOKEN_URL),
    ]
    assert sent_posts[2][2] == {"sequence": 0, "user_input": {"status": "fallback"}}
    assert sent_posts[3][2] == {"response": "123456"}
    assert sent_posts[4][2] == {"sequence": 1, "user_input": {"status": "continue"}}


def test_a_failed_workflow_status_post_raises_type_error(
    http: responses.RequestsMock, clock: Clock
):
    http.post(MACHINE_URL, json={"id": "MACHINE1"})
    http.get(INQUIRIES_URL, json=challenge("sms", "validated"))
    http.post(INQUIRIES_URL, status=500)

    with pytest.raises(TypeError):
        authentication._validate_sherrif_id("DEVICE1", "WF1")


def test_refresh_token_logs_in_with_the_new_token(http: responses.RequestsMock):
    http.post(TOKEN_URL, json=TOKEN_REPLY)

    assert authentication.refresh_token("REFRESH0") == TOKEN_REPLY
    assert posts(http) == [
        (
            "POST",
            TOKEN_URL,
            {"grant_type": "refresh_token", "refresh_token": "REFRESH0", "client_id": CLIENT_ID},
        )
    ]
    assert SESSION.headers["Authorization"] == "Bearer ACCESS1"
    assert interim.LOGGED_IN is True


def test_refresh_token_failure_returns_none(http: responses.RequestsMock):
    http.post(TOKEN_URL, status=400, json={"error": "invalid_grant"})

    assert authentication.refresh_token("REFRESH0") is None
    assert interim.LOGGED_IN is False


def test_logout_removes_the_authorization_header(logged_in: None):
    sessions.update_session("Authorization", "Bearer ACCESS1")

    authentication.logout()

    assert "Authorization" not in SESSION.headers
    assert interim.LOGGED_IN is False
