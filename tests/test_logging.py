"""No log message holds the data issue #9 lists.

Each test drives a path that used to print an account number, a session value, a cookie,
a header, a response body, a verification ID or a query string, with every one of them
set to a known value, and checks the formatted log, tracebacks included, and each
record's message and arguments for those values.
"""

import logging
from typing import Any

import pytest
import requests
import responses
from responses import matchers

from greenrobin_stocks import request, stocks
from greenrobin_stocks.globals import SESSION
from tests.conftest import API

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
PROMPT_URL = f"{API}/push/{CHALLENGE_ID}/get_prompts_status/"

# The same URLs as they appear in a log message.
LOGGED_ACCOUNT_URL = f"{API}/accounts/{{id}}/"


@pytest.fixture(autouse=True)
def secret_session(caplog: pytest.LogCaptureFixture) -> None:
    """Capture every level, and send a known token and cookie with each request."""
    caplog.set_level(logging.DEBUG, logger="greenrobin_stocks")
    SESSION.headers["Authorization"] = f"Bearer {HEADER}"
    SESSION.headers["Cookie"] = f"session={COOKIE}"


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

    assert request.request_get(url, payload={"secret": QUERY}) is None

    assert f"GET {logged_url} failed with status {status}" in messages(caplog)
    assert_clean(caplog)


def test_get_body_that_is_not_json(http: responses.RequestsMock, caplog: pytest.LogCaptureFixture):
    http.get(ACCOUNT_URL, body=BODY, headers=SECRET_HEADERS)

    assert request.request_get(ACCOUNT_URL, payload={"secret": QUERY}) is None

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

    assert request.request_get(f"{API}/positions/", "pagination") == [1]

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

    request.request_post(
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

    assert request.request_post(f"{API}/orders/{ACCOUNT}/cancel/") is None

    [message] = messages(caplog)
    assert message.startswith(
        f"JSON decode failed for POST {API}/orders/{{id}}/cancel/ (status 200)"
    )
    assert_clean(caplog)


def test_delete_error(http: responses.RequestsMock, caplog: pytest.LogCaptureFixture):
    url = f"{ACCOUNT_URL}?secret={QUERY}"
    http.delete(url, status=404, body=BODY, headers=SECRET_HEADERS)

    assert request.request_delete(url) is None

    assert messages(caplog) == [
        f"Error in request_delete: DELETE {LOGGED_ACCOUNT_URL} failed with status 404 (HTTPError)"
    ]
    assert_clean(caplog)


def test_document_error(http: responses.RequestsMock, caplog: pytest.LogCaptureFixture):
    url = f"{API}/documents/{ACCOUNT}/download/"
    http.get(url, status=404, body=BODY, headers=SECRET_HEADERS)

    assert request.request_document(url, {"secret": QUERY}) is None

    assert messages(caplog) == [f"GET {API}/documents/{{id}}/download/ failed with status 404"]
    assert_clean(caplog)
