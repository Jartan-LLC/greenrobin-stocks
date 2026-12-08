"""The interim functions on httpx2 send and return what they did on ``requests`` (3.4.16).

Each expected value is the literal one 3.4.16 sent or returned, where httpx2's own
meaning differs: ``None`` and ``True`` in a query or form body, a URL's own query beside a
payload, a final 3xx, redirects, timeouts, the session and login-flow headers, and the
types returned. The file holds only interim tests: it goes whole with the
interim session.
"""

import json
import logging
import os
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest

import greenrobin_stocks.globals as interim
from greenrobin_stocks import account, authentication, crypto, documents, request, sessions
from greenrobin_stocks._core import DEFAULT_HEADERS
from greenrobin_stocks.globals import SESSION
from tests.accounts.test_account import HOLDINGS_REPLIES
from tests.conftest import API, HttpMock, posts, sent
from tests.sessions.test_authentication import TOKEN_REPLY, Clock, challenge

pytestmark = pytest.mark.unit

URL = f"{API}/things/"
TOKEN_URL = f"{API}/oauth2/token/"
MACHINE_URL = f"{API}/pathfinder/user_machine/"
INQUIRIES_URL = f"{API}/pathfinder/inquiries/MACHINE1/user_view/"
NO_TIMEOUT = {"connect": None, "read": None, "write": None, "pool": None}


def timeout(seconds: float) -> dict[str, float]:
    return {"connect": seconds, "read": seconds, "write": seconds, "pool": seconds}


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(authentication, "time", SimpleNamespace(time=fake.time, sleep=fake.sleep))
    return fake


# The interim session


def test_the_session_follows_redirects_sets_no_timeout_and_sends_the_default_headers():
    assert isinstance(SESSION, httpx2.Client)
    assert SESSION.follow_redirects is True
    assert SESSION.timeout == httpx2.Timeout(None)
    assert {k: SESSION.headers[k] for k in DEFAULT_HEADERS} == dict(DEFAULT_HEADERS)


def test_the_default_headers_are_3_4_16s_in_their_order_without_brotli():
    assert list(DEFAULT_HEADERS.items()) == [
        ("Accept", "*/*"),
        ("Accept-Encoding", "gzip,deflate"),
        ("Accept-Language", "en-US,en;q=1"),
        ("Content-Type", "application/json"),
        ("X-Robinhood-API-Version", "1.431.4"),
        ("Origin", "https://robinhood.com"),
        ("Referer", "https://robinhood.com/"),
        ("Connection", "keep-alive"),
        (
            "User-Agent",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like "
            "Gecko) Chrome/131.0.0.0 Safari/537.36",
        ),
    ]


def test_a_session_request_carries_every_default_header(http: HttpMock):
    http.get(URL, json={})

    request.request_get(URL)

    [call] = http.calls
    assert {k: call.request.headers[k] for k in DEFAULT_HEADERS} == dict(DEFAULT_HEADERS)


# Query strings and form bodies


def test_a_get_query_drops_none_keeps_true_and_repeats_sequences(http: HttpMock):
    http.get(URL, json={})

    request.request_get(
        URL, payload={"a": None, "b": True, "c": "x y", "ids": ["1", "2"], "t": ("3",), "n": 1.5}
    )

    [call] = http.calls
    assert str(call.request.url) == f"{URL}?b=True&c=x+y&ids=1&ids=2&t=3&n=1.5"


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"symbols": "AAPL,MSFT"}, f"{URL}?x=1&symbols=AAPL%2CMSFT"),
        ({}, f"{URL}?x=1"),
        (None, f"{URL}?x=1"),
    ],
    ids=["payload", "empty", "none"],
)
def test_a_payload_follows_the_urls_own_query(
    payload: dict[str, str] | None, expected: str, http: HttpMock
):
    http.get(URL, json={})

    request.request_get(f"{URL}?x=1", payload=payload)

    [call] = http.calls
    assert str(call.request.url) == expected


def test_a_document_get_builds_its_query_the_same_way(http: HttpMock):
    http.get(URL, body=b"%PDF")

    request.request_document(f"{URL}?x=1", {"a": None, "b": True})

    [call] = http.calls
    assert str(call.request.url) == f"{URL}?x=1&b=True"


def test_a_form_body_drops_none_keeps_true_and_the_session_content_type(http: HttpMock):
    http.post(URL, json={})

    request.request_post(URL, {"a": None, "b": True, "c": "x y", "ids": ["1", "2"]})

    [call] = http.calls
    assert call.request.content == b"b=True&c=x+y&ids=1&ids=2"
    assert call.request.headers["Content-Type"] == "application/json"


@pytest.mark.parametrize("payload", [{}, None], ids=["empty", "none"])
def test_a_form_post_without_pairs_sends_no_body(payload: dict[str, str] | None, http: HttpMock):
    http.post(URL, json={})

    request.request_post(URL, payload)

    [call] = http.calls
    assert call.request.content == b""
    assert call.request.headers["Content-Length"] == "0"


def test_a_json_body_keeps_none_and_true_as_json(http: HttpMock):
    http.post(URL, json={})

    request.request_post(URL, {"a": None, "b": True}, json=True)

    assert posts(http) == [("POST", URL, {"a": None, "b": True})]


# Status, truth and failures caught


def test_a_final_3xx_is_not_an_error(http: HttpMock):
    http.get(URL, status=300, json={"k": "v"})

    assert request.request_get(URL) == {"k": "v"}


def test_a_final_3xx_on_a_delete_returns_the_response(http: HttpMock):
    http.delete(URL, status=304)

    res = request.request_delete(URL)

    assert isinstance(res, httpx2.Response)
    assert res.status_code == 304


def test_a_stored_session_answered_with_a_final_3xx_is_reused(
    http: HttpMock, clock: Clock, monkeypatch: pytest.MonkeyPatch
):
    session_file = Path(os.environ["HOME"]) / ".tokens" / "robinhood.session.json"
    session_file.parent.mkdir()
    stored = {
        "token_type": "Bearer",
        "access_token": "STORED-ACCESS",
        "refresh_token": "STORED-REFRESH",
        "device_token": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    }
    session_file.write_text(json.dumps(stored))
    http.get(f"{API}/positions/", status=304)

    result = authentication.login("user@example.com", "secret")

    assert result is not None
    assert result["detail"] == "logged in using authentication in robinhood.session.json"
    assert posts(http) == []


def test_a_document_answered_400_or_more_is_not_written(
    http: HttpMock, logged_in: None, tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    http.get(
        f"{API}/documents/",
        json={
            "results": [
                {
                    "download_url": f"{API}/documents/D1/download/",
                    "created_at": "2026-01-02T00:00:00Z",
                    "type": "account_statement",
                    "id": "D1",
                }
            ],
            "next": None,
        },
    )
    http.get(f"{API}/documents/D1/download/", status=404, body=b"%PDF")

    documents.download_all_documents(dirpath=f"{tmp_path}/")

    assert list(tmp_path.iterdir()) == []
    assert "WARNING: Could not find files of that doctype to download" in caplog.messages


def test_a_later_page_that_cannot_be_reached_ends_the_pagination(http: HttpMock):
    http.get(URL, json={"results": [1], "next": f"{URL}?cursor=2"})
    http.get(URL, query={"cursor": "2"}, body=httpx2.ConnectError("refused"))

    assert request.request_get(URL, "pagination") == [1]


def test_a_later_page_that_is_not_json_ends_the_pagination(http: HttpMock):
    http.get(URL, json={"results": [1], "next": f"{URL}?cursor=2"})
    http.get(URL, query={"cursor": "2"}, body="<html>not json</html>")

    assert request.request_get(URL, "pagination") == [1]


def test_a_workflow_status_reply_that_is_not_json_raises_type_error(http: HttpMock, clock: Clock):
    http.post(MACHINE_URL, json={"id": "MACHINE1"})
    http.get(INQUIRIES_URL, json=challenge("sms", "validated"))
    http.post(INQUIRIES_URL, body="<html>not json</html>")

    with pytest.raises(TypeError, match="the workflow status request returned no data"):
        authentication._validate_sherrif_id("DEVICE1", "WF1")


def test_a_403_login_reply_that_is_not_utf_8_is_reported_as_not_json(
    http: HttpMock, clock: Clock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.INFO, logger="greenrobin_stocks")
    http.post(TOKEN_URL, status=403, body=b"\x80\x81\x82 not json")

    assert authentication.login("user@example.com", "secret") is None

    assert f"403 Forbidden - Could not parse response from POST {API}/{{id}}/token/" in (
        caplog.messages
    )


def test_a_holding_whose_request_cannot_be_sent_is_skipped(http: HttpMock, logged_in: None):
    for url, reply in HOLDINGS_REPLIES.items():
        if url == f"{API}/quotes/":
            http.get(url, body=httpx2.ConnectError("refused"))
        else:
            http.get(url, json=reply)

    assert account.build_holdings() == {}


# Redirects and timeouts


def test_a_session_get_follows_a_redirect(http: HttpMock):
    http.get(f"{URL}old/", status=302, headers={"Location": f"{URL}new/"})
    http.get(f"{URL}new/", json={"moved": True})

    assert request.request_get(f"{URL}old/") == {"moved": True}


def test_a_login_post_follows_a_redirect(http: HttpMock, clock: Clock):
    http.post(TOKEN_URL, status=307, headers={"Location": f"{API}/oauth2/token2/"})
    http.post(f"{API}/oauth2/token2/", json=TOKEN_REPLY)

    assert authentication.login("user@example.com", "secret") == TOKEN_REPLY
    assert [(m, u) for m, u, _ in posts(http)] == [
        ("POST", TOKEN_URL),
        ("POST", f"{API}/oauth2/token2/"),
    ]


def test_session_gets_and_deletes_carry_no_timeout_and_posts_keep_theirs(http: HttpMock):
    http.get(URL, json={})
    http.delete(URL, status=204)
    http.post(URL, json={})

    request.request_get(URL)
    request.request_get(URL, jsonify_data=False)
    request.request_document(URL)
    request.request_delete(URL)
    request.request_post(URL)
    request.request_post(URL, json=True)
    request.request_post(URL, timeout=7)

    assert [c.request.extensions["timeout"] for c in http.calls] == [
        NO_TIMEOUT,
        NO_TIMEOUT,
        NO_TIMEOUT,
        NO_TIMEOUT,
        timeout(16),
        timeout(16),
        timeout(7),
    ]


def test_login_flow_requests_keep_their_timeouts(
    http: HttpMock, clock: Clock, monkeypatch: pytest.MonkeyPatch
):
    http.post(
        TOKEN_URL,
        status=403,
        json={"verification_workflow": {"id": "WF1", "workflow_status": "pending"}},
    )
    http.post(TOKEN_URL, json=TOKEN_REPLY)
    http.post(MACHINE_URL, json={"id": "MACHINE1"})
    http.get(
        INQUIRIES_URL,
        json=challenge("sms", "issued"),
    )
    http.post(f"{API}/challenge/CH1/respond/", json={"status": "validated"})
    http.post(INQUIRIES_URL, json={})
    monkeypatch.setattr("builtins.input", lambda prompt="": "123456")

    assert authentication.login("user@example.com", "secret") == TOKEN_REPLY

    assert [(sent(c)[:2], c.request.extensions["timeout"]) for c in http.calls] == [
        (("POST", TOKEN_URL), timeout(16)),
        (("POST", MACHINE_URL), timeout(16)),
        (("GET", INQUIRIES_URL), timeout(10)),
        (("POST", f"{API}/challenge/CH1/respond/"), timeout(10)),
        (("POST", INQUIRIES_URL), timeout(10)),
        (("POST", TOKEN_URL), timeout(16)),
    ]


def test_login_flow_requests_carry_no_package_header(http: HttpMock, clock: Clock):
    sessions.update_session("Authorization", "Bearer SESSION-ONLY")
    http.post(TOKEN_URL, json=TOKEN_REPLY)

    authentication.login("user@example.com", "secret", store_session=False)

    [call] = http.calls
    headers = call.request.headers
    for name in ("X-Robinhood-API-Version", "Origin", "Referer", "Authorization"):
        assert name not in headers
    assert headers["User-Agent"].startswith("python-httpx2/")


# Types returned and raised


def test_the_raw_response_functions_return_httpx2_responses(http: HttpMock):
    http.get(URL, status=404, body="nope")
    http.post(URL, status=500)
    http.delete(URL, status=204)
    http.get(f"{URL}doc/", body=b"%PDF")

    results = [
        request.request_get(URL, jsonify_data=False),
        request.request_post(URL, jsonify_data=False),
        request.request_delete(URL),
        request.request_document(f"{URL}doc/"),
    ]

    assert [type(r) for r in results] == [httpx2.Response] * 4
    assert [r.status_code for r in results if r is not None] == [404, 500, 204, 200]


def test_a_transport_error_escapes_request_document_as_httpx2s(http: HttpMock):
    http.get(URL, body=httpx2.ConnectError("refused"))

    with pytest.raises(httpx2.ConnectError, match="refused"):
        request.request_document(URL)


# The root conftest's interim reset: the first test changes the state, the second sees it
# back (pytest runs a module's tests in definition order).


def test_interim_reset_a_test_changes_the_interim_state():
    sessions.update_session("X-Changed", "1")
    sessions.set_login_state(True)
    crypto.SYMBOL_TO_ID_CACHE["ZZZ"] = "changed"

    assert SESSION.headers["X-Changed"] == "1"


def test_interim_reset_the_next_test_sees_it_back():
    assert "X-Changed" not in SESSION.headers
    assert interim.LOGGED_IN is False
    assert "ZZZ" not in crypto.SYMBOL_TO_ID_CACHE
