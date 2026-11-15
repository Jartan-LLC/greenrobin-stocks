"""No log message holds the data issue #9 lists.

Each test drives a path that used to print an account number, a session value, a cookie,
a header, a response body, a verification ID or a query string, with every one of them
set to a known value, and checks the formatted log, tracebacks included, and each
record's message and arguments for those values.
"""

import json
import logging
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import requests
import responses
from responses import matchers

from greenrobin_stocks import authentication, helper, stocks
from greenrobin_stocks.globals import SESSION
from tests.conftest import API
from tests.test_authentication import Clock, challenge

pytestmark = pytest.mark.unit

ACCOUNT = "9ACCT0001"
COOKIE = "cookie-secret-0002"
HEADER = "header-secret-0003"
BODY = "body-secret-0004"
CHALLENGE_ID = "challenge-secret-0005"
WORKFLOW_ID = "workflow-secret-0006"
MACHINE_ID = "machine-secret-0007"
QUERY = "query-secret-0008"
SECRETS = (ACCOUNT, COOKIE, HEADER, BODY, CHALLENGE_ID, WORKFLOW_ID, MACHINE_ID, QUERY)

SECRET_HEADERS = {"Set-Cookie": f"session={COOKIE}", "X-Request-Id": HEADER}
ACCOUNT_URL = f"{API}/accounts/{ACCOUNT}/"
TOKEN_URL = f"{API}/oauth2/token/"
MACHINE_URL = f"{API}/pathfinder/user_machine/"
INQUIRIES_URL = f"{API}/pathfinder/inquiries/{MACHINE_ID}/user_view/"
PROMPT_URL = f"{API}/push/{CHALLENGE_ID}/get_prompts_status/"
RESPOND_URL = f"{API}/challenge/{CHALLENGE_ID}/respond/"
TOKEN_REPLY = {
    "access_token": HEADER,
    "token_type": "Bearer",
    "refresh_token": COOKIE,
    "expires_in": 86400,
    "scope": "internal",
}

# The same URLs as they appear in a log message.
LOGGED_ACCOUNT_URL = f"{API}/accounts/{{id}}/"
LOGGED_TOKEN_URL = f"{API}/{{id}}/token/"
LOGGED_INQUIRIES_URL = f"{API}/pathfinder/inquiries/{{id}}/user_view/"
LOGGED_RESPOND_URL = f"{API}/challenge/{{id}}/respond/"


@pytest.fixture(autouse=True)
def secret_session(caplog: pytest.LogCaptureFixture) -> None:
    """Capture every level, and send a known token and cookie with each request."""
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")
    SESSION.headers["Authorization"] = f"Bearer {HEADER}"
    SESSION.headers["Cookie"] = f"session={COOKIE}"


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(authentication, "time", SimpleNamespace(time=fake.time, sleep=fake.sleep))
    return fake


@pytest.fixture
def sms_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """Answer the verification-code prompt."""
    monkeypatch.setattr("builtins.input", lambda prompt="": "123456")


def messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records]


def assert_clean(caplog: pytest.LogCaptureFixture) -> None:
    assert caplog.records, "the path logged nothing"
    for secret in SECRETS:
        assert secret not in caplog.text
        for record in caplog.records:
            assert secret not in record.getMessage()
            assert secret not in repr(record.args)
            assert all(secret not in str(arg) for arg in record.args or ())


def login() -> Any:
    return authentication.login("user@example.com", "secret")


def test_the_check_sees_exception_text_in_tracebacks(
    http: responses.RequestsMock, caplog: pytest.LogCaptureFixture
):
    url = f"{ACCOUNT_URL}?secret={QUERY}"
    http.get(url, status=404)
    with pytest.raises(requests.HTTPError) as error:
        requests.get(url, timeout=1).raise_for_status()

    logging.getLogger("greenrobin_stocks.test_logging").error("failed", exc_info=error.value)

    assert QUERY in caplog.text
    assert QUERY not in caplog.records[0].getMessage()


def test_an_error_prefix_logs_at_error(caplog: pytest.LogCaptureFixture):
    assert stocks.get_stock_historicals("AAPL", interval="decade") == [None]

    [record] = caplog.records
    assert record.levelno == logging.ERROR
    assert record.getMessage().startswith("ERROR: Interval must be")


# request_get, request_post, request_delete, request_document


@pytest.mark.parametrize(
    ("url", "status", "logged_url"),
    [
        (PROMPT_URL, 429, f"{API}/push/{{id}}/get_prompts_status/"),
        (ACCOUNT_URL, 404, LOGGED_ACCOUNT_URL),
    ],
    ids=["429", "404"],
)
def test_get_http_error(
    url: str,
    status: int,
    logged_url: str,
    http: responses.RequestsMock,
    caplog: pytest.LogCaptureFixture,
):
    http.get(url, status=status, body=BODY, headers=SECRET_HEADERS)

    assert helper.request_get(url, payload={"secret": QUERY}) is None

    assert f"GET {logged_url} failed with status {status}" in messages(caplog)
    assert_clean(caplog)


def test_get_body_that_is_not_json(http: responses.RequestsMock, caplog: pytest.LogCaptureFixture):
    http.get(ACCOUNT_URL, body=BODY, headers=SECRET_HEADERS)

    assert helper.request_get(ACCOUNT_URL, payload={"secret": QUERY}) is None

    [message] = messages(caplog)
    assert message.startswith(f"JSON decode failed for GET {LOGGED_ACCOUNT_URL} (status 200): ")
    assert_clean(caplog)


@pytest.mark.parametrize(
    ("page_2", "logged"),
    [
        ({"body": BODY}, f"JSON decode failed for GET {API}/positions/ (status 200): "),
        ({"status": 500, "body": BODY}, "Additional pages exist but could not be loaded."),
    ],
    ids=["not-json", "500"],
)
def test_pagination_failure(
    page_2: dict[str, Any],
    logged: str,
    http: responses.RequestsMock,
    caplog: pytest.LogCaptureFixture,
):
    next_page = f"{API}/positions/?account_number={ACCOUNT}&cursor={QUERY}"
    http.get(
        f"{API}/positions/",
        match=[matchers.query_param_matcher({})],
        json={"results": [1], "next": next_page},
    )
    http.get(
        f"{API}/positions/",
        match=[matchers.query_param_matcher({"account_number": ACCOUNT, "cursor": QUERY})],
        headers=SECRET_HEADERS,
        **page_2,
    )

    assert helper.request_get(f"{API}/positions/", "pagination") == [1]

    assert any(message.startswith(logged) for message in messages(caplog))
    assert_clean(caplog)


@pytest.mark.parametrize(
    ("reply", "raise_for_status", "logged"),
    [
        ({"status": 400, "json": {"detail": BODY}}, True, "status 400 (HTTPError)"),
        ({"status": 400, "json": {"non_field_errors": [BODY]}}, True, "status 400 (HTTPError)"),
        (
            {"status": 500, "json": {"detail": BODY, "non_field_errors": [BODY]}},
            False,
            "status 500 (Exception)",
        ),
        ({"status": 500, "body": BODY}, False, "status 500 (Exception)"),
    ],
    ids=["detail", "non_field_errors", "500-json", "500-text"],
)
def test_post_error(
    reply: dict[str, Any],
    raise_for_status: bool,
    logged: str,
    http: responses.RequestsMock,
    caplog: pytest.LogCaptureFixture,
):
    http.post(f"{API}/orders/{ACCOUNT}/cancel/", headers=SECRET_HEADERS, **reply)

    helper.request_post(
        f"{API}/orders/{ACCOUNT}/cancel/",
        {"account": ACCOUNT},
        raise_for_status=raise_for_status,
    )

    assert messages(caplog) == [
        f"Error in request_post: POST {API}/orders/{{id}}/cancel/ failed with {logged}"
    ]
    assert_clean(caplog)


def test_post_body_that_is_not_json(http: responses.RequestsMock, caplog: pytest.LogCaptureFixture):
    http.post(f"{API}/orders/{ACCOUNT}/cancel/", body=BODY, headers=SECRET_HEADERS)

    assert helper.request_post(f"{API}/orders/{ACCOUNT}/cancel/") is None

    [message] = messages(caplog)
    assert message.startswith(
        f"JSON decode failed for POST {API}/orders/{{id}}/cancel/ (status 200)"
    )
    assert_clean(caplog)


def test_delete_error(http: responses.RequestsMock, caplog: pytest.LogCaptureFixture):
    url = f"{ACCOUNT_URL}?secret={QUERY}"
    http.delete(url, status=404, body=BODY, headers=SECRET_HEADERS)

    assert helper.request_delete(url) is None

    assert messages(caplog) == [
        f"Error in request_delete: DELETE {LOGGED_ACCOUNT_URL} failed with status 404 (HTTPError)"
    ]
    assert_clean(caplog)


def test_document_error(http: responses.RequestsMock, caplog: pytest.LogCaptureFixture):
    url = f"{API}/documents/{ACCOUNT}/download/"
    http.get(url, status=404, body=BODY, headers=SECRET_HEADERS)

    assert helper.request_document(url, {"secret": QUERY}) is None

    assert messages(caplog) == [f"GET {API}/documents/{{id}}/download/ failed with status 404"]
    assert_clean(caplog)


# login


@pytest.mark.parametrize(
    "reply",
    [{"detail": BODY}, {"error": BODY}, {"non_field_errors": [BODY]}, {"unexpected": BODY}],
    ids=["detail", "error", "non_field_errors", "unexpected"],
)
def test_login_refusal(
    reply: dict[str, Any],
    http: responses.RequestsMock,
    clock: Clock,
    caplog: pytest.LogCaptureFixture,
):
    http.post(TOKEN_URL, status=400, json=reply, headers=SECRET_HEADERS)

    assert login() is None

    assert f"Login failed: POST {LOGGED_TOKEN_URL} returned status 400" in messages(caplog)
    assert_clean(caplog)


def test_login_403(http: responses.RequestsMock, clock: Clock, caplog: pytest.LogCaptureFixture):
    http.post(
        TOKEN_URL,
        status=403,
        json={"detail": BODY, "challenge": {"id": CHALLENGE_ID}},
        headers=SECRET_HEADERS,
    )

    assert login() is None

    assert f"403 Forbidden - POST {LOGGED_TOKEN_URL}" in messages(caplog)
    assert f"Login failed: POST {LOGGED_TOKEN_URL} returned status 403" in messages(caplog)
    assert_clean(caplog)


@pytest.mark.xfail(
    strict=True,
    raises=UnboundLocalError,
    reason="#16: login raises UnboundLocalError on a 403 whose body isn't JSON",
)
def test_login_403_with_a_body_that_is_not_json(
    http: responses.RequestsMock, clock: Clock, caplog: pytest.LogCaptureFixture
):
    http.post(TOKEN_URL, status=403, body=BODY, headers=SECRET_HEADERS)

    assert login() is None

    assert f"403 Forbidden - Could not parse response from POST {LOGGED_TOKEN_URL}" in messages(
        caplog
    )
    assert_clean(caplog)


def test_login_request_error(
    http: responses.RequestsMock, clock: Clock, caplog: pytest.LogCaptureFixture
):
    http.post(TOKEN_URL, body=requests.ReadTimeout(f"{TOKEN_URL}?{QUERY} {BODY}"))

    assert login() is None

    assert f"Login request failed: POST {LOGGED_TOKEN_URL} failed (ReadTimeout)" in messages(caplog)
    assert_clean(caplog)


def test_stored_session_error(
    http: responses.RequestsMock, clock: Clock, caplog: pytest.LogCaptureFixture
):
    session_file = Path(os.environ["HOME"]) / ".tokens" / "robinhood.session.json"
    session_file.parent.mkdir()
    session_file.write_text(
        json.dumps(
            {
                "token_type": "Bearer",
                "access_token": HEADER,
                "refresh_token": COOKIE,
                "device_token": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            }
        )
    )
    http.get(f"{API}/positions/", status=401, body=BODY, headers=SECRET_HEADERS)
    http.post(TOKEN_URL, status=400, json={"detail": BODY})

    assert login() is None

    assert (
        "ERROR: There was an issue loading session file. Authentication may be expired - "
        "logging in normally."
    ) in messages(caplog)
    assert_clean(caplog)


# The verification flows


def verification_required(http: responses.RequestsMock, **machine_reply: Any) -> None:
    """The first token POST asks for verification; the retry after it is answered."""
    http.post(
        TOKEN_URL,
        status=403,
        json={"verification_workflow": {"id": WORKFLOW_ID, "workflow_status": "pending"}},
        headers=SECRET_HEADERS,
    )
    http.post(TOKEN_URL, json=TOKEN_REPLY)
    http.post(MACHINE_URL, **(machine_reply or {"json": {"id": MACHINE_ID}}))


def test_verification_request_error(
    http: responses.RequestsMock, clock: Clock, caplog: pytest.LogCaptureFixture
):
    verification_required(http, body=requests.ReadTimeout(f"{MACHINE_URL} {BODY}"))

    assert login() is None

    assert "Verification required" in messages(caplog)
    assert (
        f"Error during verification request: POST {MACHINE_URL} failed (ReadTimeout)"
        in messages(caplog)
    )
    assert_clean(caplog)


def test_app_approval_prompt_and_its_failures(
    http: responses.RequestsMock, clock: Clock, caplog: pytest.LogCaptureFixture
):
    verification_required(http)
    http.get(INQUIRIES_URL, json=challenge("prompt", "issued", CHALLENGE_ID))
    http.get(PROMPT_URL, status=429, body=BODY, headers=SECRET_HEADERS)
    http.post(INQUIRIES_URL, body=requests.ReadTimeout(f"{INQUIRIES_URL} {BODY}"))

    assert login() is None

    [prompt] = [
        r
        for r in caplog.records
        if r.getMessage() == "Please check your Robinhood app to approve this login..."
    ]
    assert prompt.levelno == logging.WARNING
    assert f"GET {API}/push/{{id}}/get_prompts_status/ failed with status 429" in messages(caplog)
    assert (
        f"Warning: Error triggering SMS fallback: POST {LOGGED_INQUIRIES_URL} failed "
        "(ReadTimeout), continuing..."
    ) in messages(caplog)
    assert_clean(caplog)


def test_polling_error(
    http: responses.RequestsMock, clock: Clock, caplog: pytest.LogCaptureFixture
):
    verification_required(http)
    http.get(INQUIRIES_URL, body=requests.ReadTimeout(f"{INQUIRIES_URL} {BODY}"))
    http.post(INQUIRIES_URL, json={"type_context": {"result": "workflow_status_approved"}})

    assert login() == TOKEN_REPLY

    assert (
        f"Error polling verification status: GET {LOGGED_INQUIRIES_URL} failed (ReadTimeout)"
        in messages(caplog)
    )
    assert_clean(caplog)


@pytest.mark.parametrize(
    ("reply", "logged"),
    [
        (
            {"status": 400, "json": {"detail": f"{BODY} has already been used"}},
            "Error: SMS submission failed (400 Bad Request)",
        ),
        (
            {"status": 400, "body": BODY},
            "Error: SMS submission failed with status 400 - Invalid request format",
        ),
        (
            {"json": {"status": "failed", "id": CHALLENGE_ID, "detail": BODY}},
            f"Warning: SMS verification failed: POST {LOGGED_RESPOND_URL} returned status 200",
        ),
        (
            {"status": 502, "json": {"detail": BODY}},
            "Error: SMS submission failed with status 502",
        ),
        ({"status": 502, "body": BODY}, "Error: SMS submission failed with status 502"),
        (
            {"body": requests.ReadTimeout(f"{RESPOND_URL} {BODY}")},
            f"Error submitting SMS code: POST {LOGGED_RESPOND_URL} failed (ReadTimeout)",
        ),
    ],
    ids=["400-json", "400-text", "200-not-validated", "502-json", "502-text", "request-error"],
)
@pytest.mark.usefixtures("clock", "sms_code")
def test_sms_code_failure(
    reply: dict[str, Any],
    logged: str,
    http: responses.RequestsMock,
    caplog: pytest.LogCaptureFixture,
):
    verification_required(http)
    http.get(INQUIRIES_URL, json=challenge("sms", "issued", CHALLENGE_ID))
    http.post(RESPOND_URL, **reply)
    http.post(INQUIRIES_URL, json={"type_context": {"result": "workflow_status_approved"}})

    assert login() == TOKEN_REPLY

    assert logged in messages(caplog)
    assert_clean(caplog)


@pytest.mark.usefixtures("clock", "sms_code")
def test_workflow_finalization_error(
    http: responses.RequestsMock, caplog: pytest.LogCaptureFixture
):
    verification_required(http)
    http.get(INQUIRIES_URL, json=challenge("sms", "issued", CHALLENGE_ID))
    http.post(RESPOND_URL, json={"status": "validated", "id": CHALLENGE_ID})
    http.post(INQUIRIES_URL, body=requests.ReadTimeout(f"{INQUIRIES_URL} {BODY}"))

    assert login() == TOKEN_REPLY

    assert (
        f"Warning: Error finalizing workflow: POST {LOGGED_INQUIRIES_URL} failed (ReadTimeout)"
        in messages(caplog)
    )
    assert_clean(caplog)
