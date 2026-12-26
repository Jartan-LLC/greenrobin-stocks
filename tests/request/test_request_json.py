"""GET, POST, PATCH and DELETE through the request path: results, refusals, unexpected answers, builds.

Each case runs on ``Client`` and on ``AsyncClient`` through the harness, sending through the
core's driver as an area's method does: ``run_routine(client, request(client._state, ...))``.
"""

import pytest

from greenrobin_stocks import (
    Client,
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request import JSONValue, paginate, read_document, request
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock, sent
from tests.harness import run_routine
from tests.request.support import (
    ACCOUNT_NUMBER,
    ACCOUNT_URL,
    HTML,
    QUERY_VALUE,
    REDACTED_ACCOUNT_URL,
    REFUSAL,
    SAID,
    TOO_DEEP,
    URL,
    assert_no_secret,
    assert_unchained,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

METHODS: tuple[Method, ...] = ("GET", "POST", "PATCH", "DELETE")


def refused(client: Client, method: Method, url: str = URL) -> RequestRefusedError:
    with pytest.raises(RequestRefusedError) as raised:
        run_routine(client, request(client._state, method, url))
    assert type(raised.value) is RequestRefusedError
    assert_unchained(raised.value)
    return raised.value


def unexpected(client: Client, method: Method, url: str = URL) -> UnexpectedResponseError:
    with pytest.raises(UnexpectedResponseError) as raised:
        run_routine(client, request(client._state, method, url))
    assert_unchained(raised.value)
    return raised.value


# A GET with query parameters returns the decoded object or list


@pytest.mark.parametrize("body", [{"symbol": "AAPL", "price": "1.50"}, [{"id": 1}, 2, None]])
def test_a_get_sends_its_params_and_returns_the_decoded_body(
    client: Client, http: HttpMock, body: JSONValue
):
    http.get(URL, query={"symbol": "AAPL", "page_size": "2"}, json=body)

    result = run_routine(
        client, request(client._state, "GET", URL, params={"symbol": "AAPL", "page_size": 2})
    )

    assert result == body
    [call] = http.calls
    assert dict(call.request.url.params) == {"symbol": "AAPL", "page_size": "2"}


# A POST sends its payload and returns the decoded object


def test_a_post_sends_its_json_payload_and_returns_the_decoded_object(
    client: Client, http: HttpMock
):
    http.post(URL, status=201, json={"id": "synthetic-order", "state": "queued"})

    result = run_routine(
        client, request(client._state, "POST", URL, json={"symbol": "AAPL", "quantity": "1"})
    )

    assert result == {"id": "synthetic-order", "state": "queued"}
    [call] = http.calls
    assert sent(call) == ("POST", URL, {"symbol": "AAPL", "quantity": "1"})


def test_a_post_sends_its_form_payload(client: Client, http: HttpMock):
    http.post(URL, status=201, json={"ok": True})

    result = run_routine(
        client, request(client._state, "POST", URL, data={"grant_type": "synthetic"})
    )

    assert result == {"ok": True}
    [call] = http.calls
    assert sent(call) == ("POST", URL, {"grant_type": "synthetic"})


# A DELETE's decoded object; an empty 2xx POST, PATCH or DELETE gives None


def test_a_delete_returns_the_decoded_object(client: Client, http: HttpMock):
    http.delete(URL, json={"cancelled": True})

    assert run_routine(client, request(client._state, "DELETE", URL)) == {"cancelled": True}


@pytest.mark.parametrize("status", [204, 200])
@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_an_empty_2xx_answer_to_a_post_patch_or_delete_is_no_value(
    client: Client, http: HttpMock, method: Method, status: int
):
    http.add(method, URL, status=status)

    assert run_routine(client, request(client._state, method, URL)) is None


# A status outside 200-299 raises "Robinhood refused"


@pytest.mark.parametrize("status", [400, 403, 404, 500])
@pytest.mark.parametrize("method", METHODS)
def test_a_failure_status_raises_refused_with_status_and_decoded_body(
    client: Client, http: HttpMock, method: Method, status: int
):
    http.add(method, URL, status=status, json=REFUSAL)

    exc = refused(client, method)

    assert (exc.status, exc.body, exc.method, exc.url) == (status, REFUSAL, method, URL)
    assert str(exc) == f"Robinhood refused: {method} {URL}, status {status}{SAID}"


@pytest.mark.parametrize("status", [400, 401, 402, 403])
def test_a_post_rejection_3_4_16_returned_as_data_raises(
    client: Client, http: HttpMock, status: int
):
    http.post(URL, status=status, json=REFUSAL)

    exc = refused(client, "POST")

    assert (exc.status, exc.body) == (status, REFUSAL)


def test_a_refusal_with_a_non_json_body_gives_the_body_as_received(client: Client, http: HttpMock):
    # 502, not 503: a GET answered 503 is retried and then raises RetryLaterError.
    http.get(URL, status=502, body=HTML, headers={"Content-Type": "text/html"})

    exc = refused(client, "GET")

    assert (exc.status, exc.body) == (502, HTML)


def test_a_refusal_with_json_nested_too_deep_to_decode_gives_the_body_as_received(
    client: Client, http: HttpMock
):
    http.get(URL, status=502, body=TOO_DEEP)

    exc = refused(client, "GET")

    assert (exc.status, exc.body) == (502, TOO_DEEP)


def test_a_refusal_with_an_empty_body_gives_an_empty_body(client: Client, http: HttpMock):
    http.delete(URL, status=404)

    assert refused(client, "DELETE").body == ""


# A 2xx body the path can't use raises "unexpected answer"


@pytest.mark.parametrize(
    "body",
    [HTML, '{"results": [1, 2', "", " \n", TOO_DEEP],
    ids=["html", "truncated", "empty", "whitespace", "too-deep"],
)
def test_a_get_answered_with_a_body_that_isnt_json_raises_unexpected(
    client: Client, http: HttpMock, body: str
):
    http.get(URL, body=body)

    exc = unexpected(client, "GET")

    assert (exc.status, exc.body) == (200, body)
    assert (
        str(exc)
        == f"unexpected answer: GET {URL}, status 200: the body isn't JSON; {ANSWER_CLAUSE}"
    )


@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_a_post_patch_or_delete_answered_with_a_non_empty_body_that_isnt_json_raises_unexpected(
    client: Client, http: HttpMock, method: Method
):
    http.add(method, URL, status=201, body=HTML)

    exc = unexpected(client, method)

    assert (exc.status, exc.body) == (201, HTML)


# Refused and unexpected: the message holds no account number, query value or header value,
# and of the body only a refusal's reason


def test_a_refusal_message_holds_neither_ids_nor_query_nor_body_nor_headers(
    client: Client, http: HttpMock
):
    body = {**REFUSAL, "number": ACCOUNT_NUMBER, "cursor": QUERY_VALUE, "synthetic_key": "code"}
    http.get(ACCOUNT_URL, status=400, json=body)

    exc = refused(client, "GET", ACCOUNT_URL)

    assert exc.url == REDACTED_ACCOUNT_URL
    assert str(exc) == f"Robinhood refused: GET {REDACTED_ACCOUNT_URL}, status 400{SAID}"
    assert_no_secret(exc, "number", "cursor", "synthetic_key", "code")


def test_an_unexpected_answer_message_holds_neither_ids_nor_query_nor_body(
    client: Client, http: HttpMock
):
    http.get(ACCOUNT_URL, body=HTML)

    exc = unexpected(client, "GET", ACCOUNT_URL)

    assert exc.url == REDACTED_ACCOUNT_URL
    assert_no_secret(exc, HTML, "synthetic error page")


# The build keeps a URL's own query, the entry's params winning key by key


def test_a_urls_own_query_is_kept_and_an_entry_param_overrides_one_of_its_keys(
    client: Client, http: HttpMock
):
    http.get(URL, json={})

    run_routine(
        client,
        request(
            client._state,
            "GET",
            f"{URL}?cursor=abc&page_size=2",
            params={"page_size": 9, "symbol": "AAPL"},
        ),
    )

    [call] = http.calls
    assert list(call.request.url.params.multi_items()) == [
        ("cursor", "abc"),
        ("page_size", "9"),
        ("symbol", "AAPL"),
    ]


def test_a_urls_own_query_is_sent_when_no_params_are_given(client: Client, http: HttpMock):
    http.get(f"{URL}?cursor=abc", json={})

    run_routine(client, request(client._state, "GET", f"{URL}?cursor=abc"))

    [call] = http.calls
    assert str(call.request.url) == f"{URL}?cursor=abc"


# No package-set Content-Type; httpx2 derives one from json= or data=


def test_a_get_carries_no_package_content_type(client: Client, http: HttpMock):
    client._state.set_header("content-type", "text/synthetic")
    http.get(URL, json={})

    run_routine(client, request(client._state, "GET", URL))

    [call] = http.calls
    assert "content-type" not in call.request.headers
    assert call.request.headers["Authorization"]


@pytest.mark.parametrize(
    ("payload", "content_type"),
    [
        ({"json": {"a": "1"}}, "application/json"),
        ({"data": {"a": "1"}}, "application/x-www-form-urlencoded"),
    ],
)
def test_a_post_carries_the_content_type_httpx2_derives_from_its_body(
    client: Client, http: HttpMock, payload: dict[str, dict[str, str]], content_type: str
):
    client._state.set_header("Content-Type", "text/synthetic")
    http.post(URL, json={})

    run_routine(client, request(client._state, "POST", URL, **payload))  # pyright: ignore[reportArgumentType]

    [call] = http.calls
    assert call.request.headers.get_list("content-type") == [content_type]


def test_json_and_data_together_raise_before_anything_is_sent(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"json= and data="):
        run_routine(client, request(client._state, "POST", URL, json={"a": "1"}, data={"a": "1"}))

    assert http.calls == []


# With the logged-in client's hook, which does nothing, ``hooked`` is accepted by every entry
# and changes nothing


@pytest.mark.parametrize("hooked", [True, False])
def test_with_the_logged_in_clients_hook_every_entry_sends_the_same_request_hooked_or_not(
    client: Client, http: HttpMock, hooked: bool
):
    http.get(URL, query={"k": "v"}, json={"results": [1], "next": None})

    results = [
        run_routine(client, request(client._state, "GET", URL, params={"k": "v"}, hooked=hooked)),
        run_routine(client, read_document(client._state, URL, params={"k": "v"}, hooked=hooked)),
        run_routine(client, paginate(client._state, URL, params={"k": "v"}, hooked=hooked)),
    ]

    assert results == [{"results": [1], "next": None}, b'{"results":[1],"next":null}', [1]]
    assert [str(call.request.url) for call in http.calls] == [f"{URL}?k=v"] * 3
    assert len({tuple(call.request.headers.multi_items()) for call in http.calls}) == 1


def test_every_kind_is_a_request_failure(client: Client, http: HttpMock):
    http.get(URL, status=500)

    with pytest.raises(RequestFailedError):
        run_routine(client, request(client._state, "GET", URL))
