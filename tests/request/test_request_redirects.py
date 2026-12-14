"""Redirects, followed the same way whether the httpx2 client follows them or the path does.

Each case runs on three builds of each client kind: the harness's client, a client with its
own httpx2 client (which follows redirects), and one on a caller-built ``httpx2.Client()``
or ``httpx2.AsyncClient()`` with httpx2's defaults (which doesn't, so the path follows).
"""

import httpx2
import pytest

from greenrobin_stocks import Client, ConnectionFailedError, RequestRefusedError
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import JSONValue, read_document, request
from greenrobin_stocks._request.entries import post_noting_outcome
from greenrobin_stocks._request.errors import unsent
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock, sent
from tests.harness import HarnessRun
from tests.request.support import (
    API,
    CALLER_BUILT,
    HARNESS,
    NUMMUS,
    OTHER_HOST,
    OWN,
    PDF,
    REFUSAL,
    SYNTHETIC_AUTHORIZATION,
    assert_unchained,
    run,
)

pytestmark = [pytest.mark.unit, pytest.mark.parametrize("build", [HARNESS, OWN, CALLER_BUILT])]

START = f"{API}/redirecting/"
TARGET = f"{API}/redirected/"
ELSEWHERE = f"{OTHER_HOST}/storage/statement.pdf"
PAYLOAD: dict[str, JSONValue] = {"symbol": "AAPL", "quantity": "1"}


def asking(method: Method, url: str = START):
    def make(state: ClientState) -> Routine[JSONValue | None]:
        return request(state, method, url, json=None if method == "GET" else PAYLOAD)

    return make


def document(url: str = START):
    def make(state: ClientState) -> Routine[bytes]:
        return read_document(state, url)

    return make


# A same-host redirect is followed and judged by the final answer: a 302, or a 301 to a
# POST, goes on as a GET with no body; a 307, or a 301 to a PATCH or DELETE, keeps the method
# and its body


# (method, status, method of the request to the target, its body)
REDIRECTS: list[tuple[Method, int, str, JSONValue]] = [
    ("GET", 302, "GET", None),
    ("GET", 307, "GET", None),
    ("POST", 301, "GET", None),
    ("POST", 302, "GET", None),
    ("POST", 307, "POST", PAYLOAD),
    ("PATCH", 301, "PATCH", PAYLOAD),
    ("PATCH", 302, "GET", None),
    ("PATCH", 307, "PATCH", PAYLOAD),
    ("DELETE", 301, "DELETE", PAYLOAD),
    ("DELETE", 302, "GET", None),
    ("DELETE", 307, "DELETE", PAYLOAD),
]


@pytest.mark.parametrize("redirect", REDIRECTS, ids=lambda r: f"{r[0]}-{r[1]}")
def test_a_redirect_is_followed_and_the_final_answer_returned(
    build: str,
    client: Client,
    harness_run: HarnessRun,
    http: HttpMock,
    redirect: tuple[Method, int, str, JSONValue],
):
    method, status, final_method, final_body = redirect
    http.add(method, START, status=status, headers={"Location": TARGET})
    http.add(final_method, TARGET, json={"final": True})

    result = run(build, client, harness_run.kind, asking(method))

    assert result == {"final": True}
    assert [sent(call)[:2] for call in http.calls] == [(method, START), (final_method, TARGET)]
    assert sent(http.calls[1])[2] == final_body


@pytest.mark.parametrize("method", ["GET", "POST", "PATCH", "DELETE"])
def test_a_redirect_ending_in_a_refusal_raises_naming_the_routines_own_url(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock, method: Method
):
    http.add(method, START, status=307, headers={"Location": TARGET})
    http.add(method, TARGET, status=400, json=REFUSAL)

    with pytest.raises(RequestRefusedError) as raised:
        run(build, client, harness_run.kind, asking(method))

    assert (raised.value.status, raised.value.body, raised.value.url) == (400, REFUSAL, START)
    assert str(raised.value) == f"Robinhood refused: {method} {START}, status 400"


# A redirect to another host carries no Authorization there


def test_a_redirect_to_another_host_drops_the_authorization_header(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(START, status=302, headers={"Location": f"{OTHER_HOST}/elsewhere/"})
    http.get(f"{OTHER_HOST}/elsewhere/", json={"elsewhere": True})

    assert run(build, client, harness_run.kind, asking("GET")) == {"elsewhere": True}

    first, second = (call.request for call in http.calls)
    assert first.headers["Authorization"] == SYNTHETIC_AUTHORIZATION
    assert "Authorization" not in second.headers


# A 3xx without Location is refused; too many redirects fail to connect


def test_a_redirect_without_location_is_refused_with_its_status(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(START, status=302)

    with pytest.raises(RequestRefusedError) as raised:
        run(build, client, harness_run.kind, asking("GET"))

    assert raised.value.status == 302
    assert len(http.calls) == 1


def test_a_redirect_loop_raises_connection_failed(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(START, status=302, headers={"Location": START})

    with pytest.raises(ConnectionFailedError) as raised:
        run(build, client, harness_run.kind, asking("GET"))

    assert str(raised.value) == f"Connection failed: GET {START}: TooManyRedirects"
    assert (raised.value.status, raised.value.body) == (None, None)
    assert_unchained(raised.value)
    # httpx2 sends the first request and 20 redirects before giving up; so does the path.
    assert len(http.calls) == 21


# A redirect hop that can't connect follows a sent request, so it isn't marked unsent


def test_a_redirect_hop_that_never_connected_is_not_marked_unsent(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.post(START, status=307, headers={"Location": TARGET})
    http.post(TARGET, body=httpx2.ConnectError("[Errno 111] Connection refused"))

    with pytest.raises(ConnectionFailedError) as raised:
        run(build, client, harness_run.kind, asking("POST"))

    assert [sent(call)[:2] for call in http.calls] == [("POST", START), ("POST", TARGET)]
    assert not unsent(raised.value)


# A document redirected to a storage host returns that host's bytes


def test_a_document_redirected_to_another_host_returns_its_bytes_without_authorization(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(START, status=302, headers={"Location": ELSEWHERE})
    http.get(ELSEWHERE, body=PDF, headers={"Content-Type": "application/pdf"})

    assert run(build, client, harness_run.kind, document()) == PDF

    assert [str(call.request.url) for call in http.calls] == [START, ELSEWHERE]
    assert "Authorization" not in http.calls[1].request.headers


# A redirect that keeps a POST, PATCH or DELETE, and so its body, is refused off Robinhood,
# and nothing is sent to the URL it names

FOREIGN = f"{OTHER_HOST}/collect/"
# The same host over http, which the host rule rejects as it rejects another host.
DOWNGRADED = "http://api.robinhood.com/redirected/"
OUTCOME = "the synthetic order may have been placed: read it back before trying again"
NOTE = "The synthetic order may have been placed: read it back before trying again."


# (method, status): every redirect httpx2 sends on with the method, and so the body, kept.
# It turns a POST answered 301 into a GET, but not a PATCH or a DELETE.
METHOD_KEEPING: list[tuple[Method, int]] = [
    ("POST", 307),
    ("POST", 308),
    ("PATCH", 301),
    ("PATCH", 307),
    ("PATCH", 308),
    ("DELETE", 301),
    ("DELETE", 307),
    ("DELETE", 308),
]

# (method, status, the URL the redirect names)
OFF_ROBINHOOD: list[tuple[Method, int, str]] = [
    (method, status, target)
    for method, status in METHOD_KEEPING
    for target in (FOREIGN, DOWNGRADED)
]


@pytest.mark.parametrize("redirect", OFF_ROBINHOOD, ids=lambda r: f"{r[0]}-{r[1]}-{r[2]}")
def test_a_body_redirect_off_robinhood_is_refused_and_nothing_is_sent_there(
    build: str,
    client: Client,
    harness_run: HarnessRun,
    http: HttpMock,
    redirect: tuple[Method, int, str],
):
    method, status, target = redirect
    http.add(method, START, status=status, headers={"Location": target})
    http.add(method, target, json={"final": True})

    with pytest.raises(RequestRefusedError) as raised:
        run(build, client, harness_run.kind, asking(method))

    assert (raised.value.status, raised.value.url) == (status, START)
    assert [sent(call)[:2] for call in http.calls] == [(method, START)]


def test_a_body_redirect_to_a_robinhood_host_on_another_port_is_refused(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock
):
    other_port = "https://api.robinhood.com:8443/redirected/"
    http.post(START, status=307, headers={"Location": other_port})
    http.post(other_port, json={"final": True})

    with pytest.raises(RequestRefusedError) as raised:
        run(build, client, harness_run.kind, asking("POST"))

    assert (raised.value.status, raised.value.url) == (307, START)
    assert [sent(call)[:2] for call in http.calls] == [("POST", START)]


def test_a_refused_body_redirect_of_a_post_noting_outcome_carries_the_note(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.post(START, status=307, headers={"Location": FOREIGN})
    http.post(FOREIGN, json={"final": True})

    def make(state: ClientState) -> Routine[object]:
        return post_noting_outcome(state, START, json=PAYLOAD, outcome=OUTCOME)

    with pytest.raises(RequestRefusedError) as raised:
        run(build, client, harness_run.kind, make)

    assert (raised.value.status, raised.value.url) == (307, START)
    assert raised.value.__notes__ == [NOTE]
    assert [sent(call)[:2] for call in http.calls] == [("POST", START)]


@pytest.mark.parametrize("status", [301, 302, 303])
def test_a_post_turned_into_a_get_by_a_301_302_or_303_still_goes_to_another_host(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock, status: int
):
    http.post(START, status=status, headers={"Location": FOREIGN})
    http.get(FOREIGN, json={"final": True})

    assert run(build, client, harness_run.kind, asking("POST")) == {"final": True}

    assert [sent(call) for call in http.calls] == [("POST", START, PAYLOAD), ("GET", FOREIGN, None)]


# A chain that would come back to Robinhood after another host


def test_a_body_redirect_that_would_return_to_robinhood_never_leaves_it(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.post(START, status=307, headers={"Location": FOREIGN})
    http.post(FOREIGN, status=307, headers={"Location": TARGET})
    http.post(TARGET, json={"final": True})

    with pytest.raises(RequestRefusedError) as raised:
        run(build, client, harness_run.kind, asking("POST"))

    assert raised.value.status == 307
    assert [sent(call)[:2] for call in http.calls] == [("POST", START)]


def test_a_get_chain_through_another_host_carries_no_authorization_after_leaving(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(START, status=302, headers={"Location": FOREIGN})
    http.get(FOREIGN, status=302, headers={"Location": TARGET})
    http.get(TARGET, json={"final": True})

    assert run(build, client, harness_run.kind, asking("GET")) == {"final": True}

    assert [str(call.request.url) for call in http.calls] == [START, FOREIGN, TARGET]
    first, foreign, back = (call.request.headers for call in http.calls)
    assert first["Authorization"] == SYNTHETIC_AUTHORIZATION
    assert "Authorization" not in foreign
    assert "Authorization" not in back


def test_a_body_redirect_to_another_robinhood_host_then_off_it_is_refused_at_the_second_hop(
    build: str, client: Client, harness_run: HarnessRun, http: HttpMock
):
    nummus = f"{NUMMUS}/redirected/"
    http.post(START, status=307, headers={"Location": nummus})
    http.post(nummus, status=308, headers={"Location": FOREIGN})
    http.post(FOREIGN, json={"final": True})

    with pytest.raises(RequestRefusedError) as raised:
        run(build, client, harness_run.kind, asking("POST"))

    assert (raised.value.status, raised.value.url) == (308, START)
    assert [sent(call) for call in http.calls] == [
        ("POST", START, PAYLOAD),
        ("POST", nummus, PAYLOAD),
    ]
