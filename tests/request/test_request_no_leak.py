"""The request path, run inside the leak check: no planted value in a record or a message.

Each case plants the synthetic set in the ``Authorization`` header, the URL's path and
query, the JSON and form payloads and the answers' bodies, and the refusal cases plant it, a
key and an email address in the ``detail`` the message quotes. Each runs inside
``leak_check(*SWEPT)`` on both clients: the harness's client, which follows redirects,
and a client on a caller-built httpx2 client, which doesn't. The check sees httpx2's own
records too, so they prove the record filter on every answered request and hop.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import install_session_hook, paginate, read_document, request
from greenrobin_stocks._request.redaction import redacted_url
from tests.conftest import HttpMock
from tests.harness import HarnessRun, run_routine
from tests.request.leak_check import leak_check
from tests.request.support import (
    API,
    OTHER_HOST,
    PLANTED,
    PLANTED_ACCESS_TOKEN,
    PLANTED_ACCOUNT_NUMBER,
    PLANTED_ACCOUNT_PATH,
    PLANTED_AUTHORIZATION,
    PLANTED_DEVICE_TOKEN,
    PLANTED_MFA_SECRET,
    PLANTED_PASSWORD,
    PLANTED_REFRESH_TOKEN,
    REDACTED_PLANTED_ACCOUNT_PATH,
    RecordingHook,
    caller_http,
    close_http,
    logging_state,
    run_built,
)

pytestmark = pytest.mark.unit

# The URL asked for: the account number in a path segment and the query, the device token
# in the query.
ASKED = f"{PLANTED_ACCOUNT_PATH}?account={PLANTED_ACCOUNT_NUMBER}&device={PLANTED_DEVICE_TOKEN}"
# An answer's body holding the planted tokens and account number.
BODY = {
    "access_token": PLANTED_ACCESS_TOKEN,
    "refresh_token": PLANTED_REFRESH_TOKEN,
    "account_number": PLANTED_ACCOUNT_NUMBER,
}
# A key-like value and an email address, planted only in a refusal's quoted reason. The
# address's user part is what the check looks for: it holds no ``@`` or ``.``, and finding it
# finds any copy of the whole address.
PLANTED_KEY = "key-4f9c2e71-8a3b-4d6e-9f10-2b7c5a8e3d41"
PLANTED_EMAIL_USER = "planted-owner"
SWEPT = (*PLANTED, PLANTED_KEY, PLANTED_EMAIL_USER)
# Robinhood's reason holding each planted kind, and the reason as the message quotes it.
REASON = (
    f"Account {PLANTED_ACCOUNT_NUMBER} token {PLANTED_ACCESS_TOKEN} key {PLANTED_KEY}"
    f" for {PLANTED_EMAIL_USER}@example.com refused"
)
MASKED_REASON = "Account {id} token acc-{id} key key-{id}-{id}-{id}-{id}-{id} for {id} refused"
DETAIL_BODY = {**BODY, "detail": REASON}
ERRORS_BODY = {**BODY, "errors": [{"attr": None, "detail": REASON}]}
TEXT_BODY = f"synthetic page for {PLANTED_ACCOUNT_NUMBER} with {PLANTED_ACCESS_TOKEN}"
PAYLOAD: dict[str, object] = {
    "password": PLANTED_PASSWORD,
    "mfa_code": PLANTED_MFA_SECRET,
    "device_token": PLANTED_DEVICE_TOKEN,
    "refresh_token": PLANTED_REFRESH_TOKEN,
}
FORM = {key: str(value) for key, value in PAYLOAD.items()}
PAGES = f"{API}/synthetic-pages/"
NEXT_PAGE = f"{PAGES}?account={PLANTED_ACCOUNT_NUMBER}"
STORAGE = f"{OTHER_HOST}/storage/{PLANTED_ACCOUNT_NUMBER}/?signature={PLANTED_ACCESS_TOKEN}"

Make = Callable[[ClientState], Routine[object]]


@dataclass(frozen=True)
class Case:
    """One path case: its replies, its routine, and the exception it raises, if any."""

    name: str
    register: Callable[[HttpMock], None]
    make: Make
    raises: type[RequestFailedError] | None = None
    hooked: bool = False
    # False when the transport raises before any answer, so httpx2 logs nothing.
    answered: bool = True


def asking(method: str, *, url: str = ASKED, **parts: object) -> Make:
    def make(state: ClientState) -> Routine[object]:
        return request(state, method, url, **parts)  # pyright: ignore[reportArgumentType]

    return make


def reading_document(state: ClientState) -> Routine[object]:
    return read_document(state, ASKED)


def reading_pages(state: ClientState) -> Routine[object]:
    return paginate(state, ASKED)


def replies(*registrations: tuple[str, str, dict[str, object]]) -> Callable[[HttpMock], None]:
    def register(http: HttpMock) -> None:
        for method, url, reply in registrations:
            http.add(method, url, **reply)  # pyright: ignore[reportArgumentType]

    return register


GZIP = {"Content-Encoding": "gzip"}
RETRY_NOW = {"Retry-After": "0"}

CASES = [
    Case("get", replies(("GET", PLANTED_ACCOUNT_PATH, {"json": BODY})), asking("GET")),
    Case(
        "json-post",
        replies(("POST", PLANTED_ACCOUNT_PATH, {"json": BODY})),
        asking("POST", json=PAYLOAD),
    ),
    Case(
        "form-post",
        replies(("POST", PLANTED_ACCOUNT_PATH, {"json": BODY})),
        asking("POST", data=FORM),
    ),
    Case(
        "patch",
        replies(("PATCH", PLANTED_ACCOUNT_PATH, {"json": BODY})),
        asking("PATCH", json=PAYLOAD),
    ),
    Case("delete", replies(("DELETE", PLANTED_ACCOUNT_PATH, {"json": BODY})), asking("DELETE")),
    Case(
        "document",
        replies(("GET", PLANTED_ACCOUNT_PATH, {"body": TEXT_BODY.encode()})),
        reading_document,
    ),
    Case(
        "pages",
        replies(
            ("GET", PLANTED_ACCOUNT_PATH, {"json": {"results": [BODY], "next": NEXT_PAGE}}),
            ("GET", PAGES, {"json": {"results": [BODY], "next": None}}),
        ),
        reading_pages,
    ),
    Case(
        "refused",
        replies(("POST", PLANTED_ACCOUNT_PATH, {"status": 400, "json": BODY})),
        asking("POST", json=PAYLOAD),
        RequestRefusedError,
    ),
    Case(
        "refused-detail",
        replies(("POST", PLANTED_ACCOUNT_PATH, {"status": 400, "json": DETAIL_BODY})),
        asking("POST", json=PAYLOAD),
        RequestRefusedError,
    ),
    Case(
        "refused-errors-detail",
        replies(("POST", PLANTED_ACCOUNT_PATH, {"status": 400, "json": ERRORS_BODY})),
        asking("POST", json=PAYLOAD),
        RequestRefusedError,
    ),
    Case(
        "retry-later-detail",
        replies(
            (
                "GET",
                PLANTED_ACCOUNT_PATH,
                {"status": 503, "headers": RETRY_NOW, "json": DETAIL_BODY},
            )
        ),
        asking("GET"),
        RetryLaterError,
    ),
    Case(
        "unexpected",
        replies(("GET", PLANTED_ACCOUNT_PATH, {"body": TEXT_BODY})),
        asking("GET"),
        UnexpectedResponseError,
    ),
    Case(
        "undecodable",
        replies(("GET", PLANTED_ACCOUNT_PATH, {"body": TEXT_BODY, "headers": GZIP})),
        asking("GET"),
        UnexpectedResponseError,
        answered=False,  # the mock's response decodes its body as it is built
    ),
    Case(
        "timed-out",
        replies(("GET", PLANTED_ACCOUNT_PATH, {"body": httpx2.ReadTimeout(TEXT_BODY)})),
        asking("GET"),
        RequestTimeoutError,
        answered=False,
    ),
    Case(
        "connection-failed",
        replies(("POST", PLANTED_ACCOUNT_PATH, {"body": httpx2.ConnectError(TEXT_BODY)})),
        asking("POST", json=PAYLOAD),
        ConnectionFailedError,
        answered=False,
    ),
    Case(
        "retried",
        replies(
            ("GET", PLANTED_ACCOUNT_PATH, {"status": 429, "headers": RETRY_NOW, "json": BODY}),
            ("GET", PLANTED_ACCOUNT_PATH, {"json": BODY}),
        ),
        asking("GET"),
    ),
    Case(
        "retry-later",
        replies(("GET", PLANTED_ACCOUNT_PATH, {"status": 503, "headers": RETRY_NOW, "json": BODY})),
        asking("GET"),
        RetryLaterError,
    ),
    Case(
        "401-resend",
        replies(
            ("POST", PLANTED_ACCOUNT_PATH, {"status": 401, "json": BODY}),
            ("POST", PLANTED_ACCOUNT_PATH, {"status": 201, "json": BODY}),
        ),
        asking("POST", json=PAYLOAD),
        hooked=True,
    ),
    Case(
        "redirect-elsewhere",
        replies(
            ("GET", PLANTED_ACCOUNT_PATH, {"status": 302, "headers": {"Location": STORAGE}}),
            ("GET", STORAGE, {"body": TEXT_BODY.encode()}),
        ),
        reading_document,
    ),
]


def planted_session(case: Case, http: HttpMock) -> Make:
    """The case's routine, on a client carrying the planted ``Authorization``."""

    def make(state: ClientState) -> Routine[object]:
        state.set_header("Authorization", PLANTED_AUTHORIZATION)
        if case.hooked:
            install_session_hook(state, RecordingHook(http))
        return (yield from case.make(state))

    return make


def answered(http: HttpMock) -> int:
    return sum(isinstance(call.response, httpx2.Response) for call in http.calls)


def httpx2_records(records: list[logging.LogRecord]) -> list[logging.LogRecord]:
    return [r for r in records if r.name == "httpx2" and r.levelno == logging.INFO]


def run_inside_the_check(case: Case, http: HttpMock, run: Callable[[Make], object]) -> None:
    before = logging_state()
    make = planted_session(case, http)
    with leak_check(*SWEPT) as check:
        if case.raises is None:
            run(make)
        else:
            with pytest.raises(case.raises) as raised:
                run(make)
            check.inspect(raised.value)
            for note in getattr(raised.value, "__notes__", []):
                check.inspect(note)

    # httpx2's record of every answered request and hop was inspected
    assert len(httpx2_records(check.records)) == answered(http)
    assert (answered(http) > 0) is case.answered
    assert logging_state() == before


# Every path case is clean on both clients


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_a_path_case_through_the_harness_client_leaks_nothing(
    case: Case, client: Client, http: HttpMock
):
    case.register(http)

    run_inside_the_check(case, http, lambda make: run_routine(client, make(client._state)))


# The same cases on a caller-built httpx2 client, which doesn't follow redirects


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_a_path_case_through_a_caller_built_client_leaks_nothing(
    case: Case, harness_run: HarnessRun, client: Client, http: HttpMock
):
    case.register(http)

    run_inside_the_check(case, http, lambda make: run_built(harness_run.kind, make, own=False))


def test_a_leaving_exception_is_inspected_like_a_passed_one(client: Client, http: HttpMock):
    http.get(PLANTED_ACCOUNT_PATH, status=404, json=BODY)
    client._state.set_header("Authorization", PLANTED_AUTHORIZATION)

    with pytest.raises(RequestRefusedError) as raised, leak_check(*PLANTED):
        run_routine(client, request(client._state, "GET", ASKED))

    assert raised.value.body == BODY


def test_a_request_sent_outside_the_library_keeps_httpx2s_full_url(
    caplog: pytest.LogCaptureFixture, harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(PLANTED_ACCOUNT_PATH, json=BODY)
    caplog.set_level(logging.INFO, logger="httpx2")
    http_client = caller_http(harness_run.kind)
    try:
        if isinstance(http_client, httpx2.Client):
            http_client.get(ASKED)
        else:
            asyncio.run(http_client.get(ASKED))
    finally:
        close_http(http_client)

    (record,) = httpx2_records(caplog.records)
    assert isinstance(record.args, tuple)
    assert record.args[1] == httpx2.URL(ASKED)
    assert PLANTED_ACCOUNT_NUMBER in record.getMessage()


# Each failure's message names the redacted URL and keeps the body as an attribute


FAILURES = [case for case in CASES if case.raises is not None]


@pytest.mark.parametrize("case", FAILURES, ids=lambda case: case.name)
def test_a_failure_names_the_redacted_url_and_keeps_its_body(
    case: Case, client: Client, http: HttpMock
):
    case.register(http)
    make = planted_session(case, http)
    assert case.raises is not None

    with leak_check(*SWEPT) as check:
        with pytest.raises(case.raises) as raised:
            run_routine(client, make(client._state))
        check.inspect(raised.value)

    exc = raised.value
    assert exc.url == REDACTED_PLANTED_ACCOUNT_PATH
    assert REDACTED_PLANTED_ACCOUNT_PATH in str(exc)
    assert (exc.__cause__, exc.__context__) == (None, None)
    if exc.status is not None:
        assert PLANTED_ACCOUNT_NUMBER in str(exc.body)


# A refusal quotes Robinhood's reason with each planted value shown as ``{id}``, so the sweep
# above checks a message that holds the quote


@pytest.mark.parametrize("body", [DETAIL_BODY, ERRORS_BODY], ids=["detail", "errors-detail"])
def test_a_refusal_quotes_the_reason_with_each_planted_value_masked(
    body: dict[str, object], client: Client, http: HttpMock
):
    http.post(PLANTED_ACCOUNT_PATH, status=400, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        run_routine(client, request(client._state, "POST", ASKED))

    assert str(raised.value) == (
        f"Robinhood refused: POST {REDACTED_PLANTED_ACCOUNT_PATH}, status 400,"
        f" saying {MASKED_REASON!r}"
    )


# The redaction rule, in the record and in the message


def test_an_account_number_in_path_query_and_fragment_shows_as_the_rule_gives_it(
    caplog: pytest.LogCaptureFixture, client: Client, http: HttpMock
):
    caplog.set_level(logging.DEBUG)
    http.get(PLANTED_ACCOUNT_PATH, status=400, json=BODY)
    url = f"{PLANTED_ACCOUNT_PATH}?account={PLANTED_ACCOUNT_NUMBER}#{PLANTED_ACCOUNT_NUMBER}"

    with pytest.raises(RequestRefusedError) as raised:
        run_routine(client, request(client._state, "GET", url))

    (record,) = [r for r in caplog.records if r.name.startswith("greenrobin_stocks")]
    assert record.args == ("GET", REDACTED_PLANTED_ACCOUNT_PATH, 400)
    assert f"{API}/accounts/{{id}}/" == REDACTED_PLANTED_ACCOUNT_PATH
    assert (
        str(raised.value) == f"Robinhood refused: GET {REDACTED_PLANTED_ACCOUNT_PATH}, status 400"
    )


# A URL the rule can't split is named by a fixed placeholder, none of it shown


@pytest.mark.parametrize(
    "url",
    ["https://a\uff03b@api.robinhood.com/accounts/?cursor=x", "http://[a@c/"],
    ids=["full-width-hash-in-userinfo", "unclosed-bracket"],
)
def test_a_url_urlsplit_refuses_is_redacted_whole(url: str):
    assert redacted_url(url) == "<unparsable URL>"
