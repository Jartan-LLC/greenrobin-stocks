"""The signed mode: a request or a paged read sent with a ``SignedMode`` the routine gives.

Each case runs on both clients through the harness. The signer here is a fake that records
each ``SigningInput`` it gets and returns made-up ``x-`` headers, a new signature per call;
no Ed25519. The redirect cases also run on a client with its own httpx2 client and one on a
caller-built httpx2 client. The mode here is the one ``signed.py`` builds: the official API's
host and ``/api/`` prefix around the fake signer. The last cases cover the ``plain_text_ok``
opt-in the signed cancel uses, which takes a 2xx ``text/plain`` answer whose body isn't JSON as
success.
"""

import json
from collections.abc import Mapping

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto_trading_api.routes import SIGNED_PAGE_HOST, SIGNED_PATH_PREFIX
from greenrobin_stocks._request import (
    JSONValue,
    Signer,
    SigningInput,
    install_session_hook,
    paginate,
    request,
)
from greenrobin_stocks._request.entries import exchange
from greenrobin_stocks._request.signing import SignedMode
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.harness import HarnessRun, run_routine
from tests.request.leak_check import leak_check
from tests.request.support import (
    CALLER_BUILT,
    HARNESS,
    OWN,
    PLANTED,
    PLANTED_AUTHORIZATION,
    REFUSAL,
    RecordingHook,
    caller_http,
    close_http,
    run,
    run_built,
)

pytestmark = pytest.mark.unit

OFFICIAL = "https://trading.robinhood.com"
ACCOUNTS = f"{OFFICIAL}/api/v1/crypto/trading/accounts/"
HOLDINGS = f"{OFFICIAL}/api/v1/crypto/trading/holdings/"
ORDERS = f"{OFFICIAL}/api/v1/crypto/trading/orders/"
ORDER: dict[str, JSONValue] = {"symbol": "BTC-USD", "side": "buy", "quantity": "0.0001"}
DATA = {"ok": True}
# A refused key is answered 401 with a text/plain body.
REFUSED_KEY = "An API credential matching the passed in api key was not found."

# The planted key and signature: letters, digits and "-" only, as the leak check asks.
PLANTED_API_KEY = "rh-api-Kq5Vx9"
PLANTED_SIGNATURE = "sig-Wm2Hd8"


class RecordingSigner:
    """A fake signer: records each input, returns the key, a timestamp and a fresh signature.

    The signature of call ``n`` (from 1) is ``f"{signature}-{n}"``, so each send's header
    names the call that made it.
    """

    def __init__(self, *, api_key: str = "rh-api-synthetic", signature: str = "sig") -> None:
        self.api_key = api_key
        self.signature = signature
        self.calls: list[SigningInput] = []

    def __call__(self, signing: SigningInput) -> Mapping[str, str]:
        self.calls.append(signing)
        return {
            "x-api-key": self.api_key,
            "x-timestamp": str(int(signing.now)),
            "x-signature": f"{self.signature}-{len(self.calls)}",
        }


def mode(signer: Signer) -> SignedMode:
    return SignedMode(signer=signer, host=SIGNED_PAGE_HOST, path_prefix=SIGNED_PATH_PREFIX)


def sending(
    state: ClientState, method: Method, url: str, signer: Signer, **parts: object
) -> Routine[JSONValue | None]:
    # exchange takes the three body and query parts as keywords with no default.
    given = {"params": None, "json": None, "data": None, **parts}
    answer = yield from exchange(state, method, url, signed=mode(signer), **given)  # pyright: ignore[reportArgumentType]
    return answer.value


def signed(
    client: Client, method: Method, url: str, signer: Signer, **parts: object
) -> JSONValue | None:
    return run_routine(client, sending(client._state, method, url, signer, **parts))


def hooked(client: Client, http: HttpMock) -> RecordingHook:
    hook = RecordingHook(http)
    install_session_hook(client._state, hook)
    return hook


# No session Authorization and no session hook


@pytest.mark.parametrize("method", ["GET", "POST", "PATCH", "DELETE"])
def test_a_signed_request_of_a_logged_in_client_carries_no_authorization_and_calls_no_hook(
    client: Client, http: HttpMock, method: Method
):
    http.add(method, ACCOUNTS, json=DATA)
    hook = hooked(client, http)
    signer = RecordingSigner()

    assert signed(client, method, ACCOUNTS, signer) == DATA

    (call,) = http.calls
    assert "Authorization" not in call.request.headers
    assert hook.records == []
    # The client is still logged in: only the signed send went without it.
    assert "Authorization" in client._state.headers()


def test_a_signed_request_with_authorized_false_is_sent_with_hooked_left_at_its_default(
    client: Client, http: HttpMock
):
    # A signed request calls no hook, so authorized=False needs no hooked=False.
    http.get(ACCOUNTS, json=DATA)
    hook = hooked(client, http)

    assert signed(client, "GET", ACCOUNTS, RecordingSigner(), authorized=False) == DATA

    (call,) = http.calls
    assert "Authorization" not in call.request.headers
    assert hook.records == []


def test_a_caller_built_clients_own_authorization_is_not_sent_either(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(ACCOUNTS, json=DATA)
    signer = RecordingSigner()
    http_client = caller_http(harness_run.kind, headers={"Authorization": PLANTED_AUTHORIZATION})

    def make(state: ClientState) -> Routine[JSONValue | None]:
        return sending(state, "GET", ACCOUNTS, signer)

    try:
        assert run_built(harness_run.kind, make, own=False, http_client=http_client) == DATA
    finally:
        close_http(http_client)

    (call,) = http.calls
    assert "Authorization" not in call.request.headers


def test_a_caller_built_clients_auth_adds_no_authorization_to_a_signed_send(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(ACCOUNTS, json=DATA)
    signer = RecordingSigner()
    # httpx2 applies a client's auth inside send(), after the request is built.
    http_client = caller_http(harness_run.kind, auth=("caller", "secret"))

    def make(state: ClientState) -> Routine[JSONValue | None]:
        return sending(state, "GET", ACCOUNTS, signer)

    try:
        assert run_built(harness_run.kind, make, own=False, http_client=http_client) == DATA
    finally:
        close_http(http_client)

    (call,) = http.calls
    assert "Authorization" not in call.request.headers
    assert call.request.headers["x-signature"] == "sig-1"


def test_a_caller_built_clients_auth_still_applies_to_an_unsigned_send(
    harness_run: HarnessRun, client: Client, http: HttpMock
):
    http.get(ACCOUNTS, json=DATA)
    http_client = caller_http(harness_run.kind, auth=("caller", "secret"))

    def make(state: ClientState) -> Routine[JSONValue | None]:
        return request(state, "GET", ACCOUNTS, hooked=False)

    try:
        assert run_built(harness_run.kind, make, own=False, http_client=http_client) == DATA
    finally:
        close_http(http_client)

    (call,) = http.calls
    assert call.request.headers["Authorization"].startswith("Basic ")


@pytest.mark.parametrize("is_signed", [True, False], ids=["signed", "unsigned"])
def test_a_robinhood_cookie_in_the_jar_goes_on_an_unsigned_send_only(
    client: Client, http: HttpMock, *, is_signed: bool
):
    http.get(ACCOUNTS, json=DATA)
    client._state.http.cookies.set("session", "cookie-Tg4Rm8", domain=".robinhood.com")

    if is_signed:
        assert signed(client, "GET", ACCOUNTS, RecordingSigner()) == DATA
    else:
        assert run_routine(client, request(client._state, "GET", ACCOUNTS, hooked=False)) == DATA

    (call,) = http.calls
    assert ("Cookie" in call.request.headers) is not is_signed


def test_a_signed_answers_set_cookie_goes_into_the_cookie_jar(client: Client, http: HttpMock):
    # The leak _request/signing.py states: httpx2's send stores every answer's cookies, so
    # the unsigned requests after it to a host the cookie matches carry it.
    set_cookie = "trade=cookie-Pz7Qn3; Domain=.robinhood.com; Path=/"
    http.get(ACCOUNTS, json=DATA, headers={"Set-Cookie": set_cookie})

    assert signed(client, "GET", ACCOUNTS, RecordingSigner()) == DATA

    assert client._state.http.cookies.get("trade", domain=".robinhood.com") == "cookie-Pz7Qn3"


# The signer: once per send, retries included, with the exact parts; its headers on that send


def test_the_signer_is_called_before_each_send_with_that_sends_exact_parts(
    client: Client, http: HttpMock
):
    url = f"{HOLDINGS}?asset_code=BTC"
    http.get(
        url, query={"asset_code": "BTC", "limit": "2"}, status=429, headers={"Retry-After": "0"}
    )
    http.get(url, query={"asset_code": "BTC", "limit": "2"}, json=DATA)
    signer = RecordingSigner()

    assert signed(client, "GET", url, signer, params={"limit": "2"}) == DATA

    path = "/api/v1/crypto/trading/holdings/?asset_code=BTC&limit=2"
    assert [(c.method, c.path, c.body) for c in signer.calls] == [("GET", path, b"")] * 2
    assert [c.request.url.raw_path.decode() for c in http.calls] == [path, path]
    # Each send carries the headers of the call made for it, and only those.
    assert [c.request.headers["x-signature"] for c in http.calls] == ["sig-1", "sig-2"]
    assert [c.request.headers.get_list("x-signature") for c in http.calls] == [["sig-1"], ["sig-2"]]


def test_the_signed_headers_go_on_that_send_only(client: Client, http: HttpMock):
    http.get(ACCOUNTS, json=DATA)
    http.get(f"{OFFICIAL}/unsigned/", json=DATA)

    signed(client, "GET", ACCOUNTS, RecordingSigner())
    run_routine(client, request(client._state, "GET", f"{OFFICIAL}/unsigned/"))

    later = http.calls[1].request.headers
    assert [name for name in ("x-api-key", "x-timestamp", "x-signature") if name in later] == []
    assert "x-api-key" not in client._state.headers()


def test_a_signed_request_keeps_its_own_headers_and_the_user_agent(client: Client, http: HttpMock):
    http.get(ACCOUNTS, json=DATA)

    signed(client, "GET", ACCOUNTS, RecordingSigner(), headers={"X-Synthetic": "own"})

    sent = http.calls[0].request.headers
    assert sent["X-Synthetic"] == "own"
    assert sent["User-Agent"].startswith("greenrobin-stocks/")
    assert sent["x-api-key"] == "rh-api-synthetic"


# A JSON body is signed as the bytes sent


@pytest.mark.parametrize("method", ["POST", "PATCH"])
def test_a_json_bodys_signed_bytes_are_the_bytes_sent(
    client: Client, http: HttpMock, method: Method
):
    http.add(method, ORDERS, status=201, json=DATA)
    signer = RecordingSigner()

    signed(client, method, ORDERS, signer, json=ORDER)

    (signing,) = signer.calls
    assert (signing.method, signing.path) == (method, "/api/v1/crypto/trading/orders/")
    assert signing.body == http.calls[0].request.content
    assert json.loads(signing.body) == ORDER


# The clock: the timestamp comes from the client's clock


def test_the_harness_clock_fixes_each_sends_timestamp(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(ACCOUNTS, status=503, headers={"Retry-After": "2"})
    http.get(ACCOUNTS, json=DATA)
    start = harness_run.clock.now()
    signer = RecordingSigner()

    signed(client, "GET", ACCOUNTS, signer)

    assert [c.now for c in signer.calls] == [start, start + 2]
    assert [c.request.headers["x-timestamp"] for c in http.calls] == [
        str(int(start)),
        str(int(start) + 2),
    ]


# Everything else is as for any request: no POST resend


def test_a_signed_post_answered_503_is_not_sent_again(client: Client, http: HttpMock):
    http.post(ORDERS, status=503, json=REFUSAL)
    signer = RecordingSigner()

    with pytest.raises(RetryLaterError) as raised:
        signed(client, "POST", ORDERS, signer, json=ORDER)

    assert (raised.value.status, raised.value.body) == (503, REFUSAL)
    assert (len(http.calls), len(signer.calls)) == (1, 1)


# Signed paging follows next only under /api/ on the official host


def test_a_signed_read_follows_next_on_the_official_host_signing_each_page(
    client: Client, http: HttpMock
):
    later = f"{HOLDINGS}?cursor=c2&limit=1"
    http.get(HOLDINGS, query={"limit": "1"}, json={"results": [1], "next": later})
    http.get(later, json={"results": [2], "next": None})
    hook = hooked(client, http)
    signer = RecordingSigner()

    pages = run_routine(
        client, paginate(client._state, HOLDINGS, params={"limit": "1"}, signed=mode(signer))
    )

    assert pages == [1, 2]
    assert [c.path for c in signer.calls] == [
        "/api/v1/crypto/trading/holdings/?limit=1",
        "/api/v1/crypto/trading/holdings/?cursor=c2&limit=1",
    ]
    assert [c.request.headers["x-signature"] for c in http.calls] == ["sig-1", "sig-2"]
    assert all("Authorization" not in c.request.headers for c in http.calls)
    assert hook.records == []


REFUSED_LINKS = [
    "https://api.robinhood.com/api/v1/crypto/trading/holdings/?cursor=c2",
    "https://nummus.robinhood.com/api/v1/crypto/trading/holdings/?cursor=c2",
    "http://trading.robinhood.com/api/v1/crypto/trading/holdings/?cursor=c2",
    "https://trading.robinhood.com:8443/api/v1/crypto/trading/holdings/?cursor=c2",
    "https://trading.robinhood.com.example.com/api/v1/crypto/trading/holdings/?cursor=c2",
    "/api/v1/crypto/trading/holdings/?cursor=c2",
    "https://synthetic-user:synthetic-pass@trading.robinhood.com/api/v1/crypto/trading/holdings/",
    "https://synthetic-user@trading.robinhood.com/api/v1/crypto/trading/holdings/",
    # The official host, outside the /api/ prefix: plainly, after httpx2 removes a dot
    # segment, and through a percent-encoded dot segment a server may resolve.
    "https://trading.robinhood.com/other/v1/crypto/trading/holdings/?cursor=c2",
    "https://trading.robinhood.com/api/../other/v1/crypto/trading/holdings/?cursor=c2",
    "https://trading.robinhood.com/api/%2e%2e/other/v1/crypto/trading/holdings/?cursor=c2",
    "https://trading.robinhood.com/apiv1/crypto/trading/holdings/?cursor=c2",
]


@pytest.mark.parametrize("link", REFUSED_LINKS)
def test_a_signed_next_link_off_the_host_or_prefix_is_refused_before_another_request(
    client: Client, http: HttpMock, link: str
):
    http.get(HOLDINGS, json={"results": [1], "next": link})
    signer = RecordingSigner()

    with pytest.raises(UnexpectedResponseError) as raised:
        run_routine(client, paginate(client._state, HOLDINGS, signed=mode(signer)))

    assert "next link" in str(raised.value)
    assert "synthetic-" not in str(raised.value)
    assert (len(http.calls), len(signer.calls)) == (1, 1)


def test_an_unsigned_read_still_follows_next_on_another_robinhood_host(
    client: Client, http: HttpMock
):
    later = "https://api.robinhood.com/api/v1/crypto/trading/holdings/?cursor=c2"
    http.get(HOLDINGS, json={"results": [1], "next": later})
    http.get(later, json={"results": [2], "next": None})

    assert run_routine(client, paginate(client._state, HOLDINGS)) == [1, 2]


# A redirect on a signed request raises before any hop, on every build of either client


@pytest.mark.parametrize("build", [HARNESS, OWN, CALLER_BUILT])
@pytest.mark.parametrize("redirect", [("GET", 302), ("GET", 307), ("POST", 307)], ids=str)
def test_a_redirect_on_a_signed_request_raises_with_no_hop_sent(
    build: str,
    client: Client,
    harness_run: HarnessRun,
    http: HttpMock,
    redirect: tuple[Method, int],
):
    method, status = redirect
    target = f"{OFFICIAL}/api/v1/crypto/trading/elsewhere/"
    http.add(method, ORDERS, status=status, headers={"Location": target})
    http.add(method, target, json=DATA)
    signer = RecordingSigner()

    def make(state: ClientState) -> Routine[JSONValue | None]:
        body = ORDER if method == "POST" else None
        return sending(state, method, ORDERS, signer, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        run(build, client, harness_run.kind, make)

    assert raised.value.status == status
    assert [str(c.request.url) for c in http.calls] == [ORDERS]
    assert len(signer.calls) == 1


# The refused answers: 401 and 403 raise RequestRefusedError, never resent


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_401_with_a_text_body_raises_refused_with_the_text_and_is_not_resent(
    client: Client, http: HttpMock, method: Method
):
    http.add(method, ACCOUNTS, status=401, body=REFUSED_KEY)
    http.add(method, ACCOUNTS, json=DATA)  # answers only a resend, which must not happen
    hook = hooked(client, http)
    signer = RecordingSigner()

    with pytest.raises(RequestRefusedError) as raised:
        signed(client, method, ACCOUNTS, signer, json=ORDER if method == "POST" else None)

    assert (raised.value.status, raised.value.body) == (401, REFUSED_KEY)
    assert (len(http.calls), len(signer.calls)) == (1, 1)
    assert hook.records == []


def test_a_403_raises_refused_with_its_body(client: Client, http: HttpMock):
    http.get(ACCOUNTS, status=403, json=REFUSAL)
    signer = RecordingSigner()

    with pytest.raises(RequestRefusedError) as raised:
        signed(client, "GET", ACCOUNTS, signer)

    assert (raised.value.status, raised.value.body) == (403, REFUSAL)
    assert len(http.calls) == 1


# The signed headers' values stay out of every record and exception


def _registered(http: HttpMock, case: str) -> type[Exception] | None:
    if case == "ok":
        http.get(ACCOUNTS, status=429, headers={"Retry-After": "0"})
        http.get(ACCOUNTS, json=DATA)
        return None
    if case == "refused-401":
        http.get(ACCOUNTS, status=401, body=REFUSED_KEY)
        return RequestRefusedError
    if case == "redirect":
        http.get(ACCOUNTS, status=302, headers={"Location": f"{OFFICIAL}/elsewhere/"})
        return RequestRefusedError
    if case == "retry-later":
        http.get(ACCOUNTS, status=503, headers={"Retry-After": "0"}, json=REFUSAL)
        return RetryLaterError
    if case == "timed-out":
        http.get(ACCOUNTS, body=httpx2.ReadTimeout("synthetic"))
        return RequestTimeoutError
    http.get(ACCOUNTS, json={"results": [1], "next": "https://api.robinhood.com/x/"})
    return UnexpectedResponseError


@pytest.mark.parametrize(
    "case", ["ok", "refused-401", "redirect", "retry-later", "timed-out", "next-refused"]
)
def test_the_signed_headers_values_are_in_no_record_or_exception(
    client: Client, http: HttpMock, case: str
):
    raises = _registered(http, case)
    signer = RecordingSigner(api_key=PLANTED_API_KEY, signature=PLANTED_SIGNATURE)
    state = client._state

    def make() -> Routine[object]:
        if case == "next-refused":
            return paginate(state, ACCOUNTS, signed=mode(signer))
        return sending(state, "GET", ACCOUNTS, signer)

    with leak_check(PLANTED_API_KEY, PLANTED_SIGNATURE, *PLANTED) as check:
        if raises is None:
            run_routine(client, make())
        else:
            with pytest.raises(raises) as raised:
                run_routine(client, make())
            check.inspect(raised.value)
            check.inspect(raised.value.__dict__)

    # The values were planted where they go: on every send.
    assert http.calls
    for call in http.calls:
        assert call.request.headers["x-api-key"] == PLANTED_API_KEY
        assert call.request.headers["x-signature"].startswith(PLANTED_SIGNATURE)
    assert any(r.name.startswith("greenrobin_stocks") for r in check.records)


# A call may opt in to take a 2xx text/plain answer that isn't JSON as success (#86)

# The same v1 cancel and text answer as ``tests/crypto_trading_api/test_signed.py`` uses.
CANCEL = f"{ORDERS}synthetic-order-1/cancel/"
SUBMITTED = "Cancel request has been submitted for order synthetic-order-1"
CANCELED: dict[str, JSONValue] = {"id": "synthetic-order-1", "state": "canceled"}


def test_with_the_flag_a_signed_post_answered_200_text_returns_none_after_one_send(
    client: Client, http: HttpMock
):
    http.post(CANCEL, body=SUBMITTED)
    signer = RecordingSigner()

    assert signed(client, "POST", CANCEL, signer, plain_text_ok=True) is None

    (call,) = http.calls
    assert call.request.method == "POST"
    assert len(signer.calls) == 1


def test_with_the_flag_a_200_json_answer_is_still_decoded(client: Client, http: HttpMock):
    http.post(CANCEL, json=CANCELED)

    assert signed(client, "POST", CANCEL, RecordingSigner(), plain_text_ok=True) == CANCELED


@pytest.mark.parametrize("content_type", ["text/html", "application/json", ""])
def test_with_the_flag_a_200_answer_of_another_type_still_raises_unexpected(
    client: Client, http: HttpMock, content_type: str
):
    http.post(CANCEL, body="<html>synthetic</html>", headers={"Content-Type": content_type})

    with pytest.raises(UnexpectedResponseError, match="the body isn't JSON") as raised:
        signed(client, "POST", CANCEL, RecordingSigner(), plain_text_ok=True)

    assert (raised.value.status, raised.value.body) == (200, "<html>synthetic</html>")
    assert len(http.calls) == 1


@pytest.mark.parametrize("status", [302, 400, 401, 403, 404])
def test_with_the_flag_a_refused_text_answer_still_raises_refused(
    client: Client, http: HttpMock, status: int
):
    http.post(
        CANCEL, status=status, headers={"Location": f"{OFFICIAL}/elsewhere/"}, body=REFUSED_KEY
    )

    with pytest.raises(RequestRefusedError) as raised:
        signed(client, "POST", CANCEL, RecordingSigner(), plain_text_ok=True)

    assert (raised.value.status, raised.value.body) == (status, REFUSED_KEY)
    assert len(http.calls) == 1


def test_without_the_flag_a_signed_200_text_answer_still_raises_unexpected(
    client: Client, http: HttpMock
):
    http.post(CANCEL, body=SUBMITTED)

    with pytest.raises(UnexpectedResponseError, match="the body isn't JSON") as raised:
        signed(client, "POST", CANCEL, RecordingSigner())

    assert (raised.value.status, raised.value.body) == (200, SUBMITTED)


def test_the_flag_without_a_signer_also_takes_a_200_text_answer_as_none(
    client: Client, http: HttpMock
):
    http.post(CANCEL, body=SUBMITTED)

    answer = run_routine(
        client,
        exchange(
            client._state, "POST", CANCEL, params=None, json=None, data=None, plain_text_ok=True
        ),
    )

    assert answer.value is None

    assert len(http.calls) == 1
