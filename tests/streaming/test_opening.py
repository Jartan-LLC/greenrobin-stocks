"""What ``stream_quotes`` sends before it returns, on both clients.

Each case runs on ``Client`` and on ``AsyncClient`` through this package's ``subscriber``. The
lookup and the token read reach the suite mock; the upgrade reaches the run's
``ScriptedStream``, which answers it and records what the client sent on the connection.
"""

import json
import logging
import os
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    ConnectionFailedError,
    IncompleteResponseError,
    LoginRequiredError,
    QuoteStreamEndedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    UnknownQuoteSymbolsError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import (
    ClientState,
    Routine,
    new_async_state,
    new_sync_state,
)
from greenrobin_stocks._request import RequestSettings, install_session_hook
from greenrobin_stocks._request.useragent import USER_AGENT
from greenrobin_stocks._streaming import protocol
from tests.conftest import UUID
from tests.harness import SYNTHETIC_AUTHORIZATION
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew
from tests.streaming import messages
from tests.streaming.conftest import Subscriber
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

ACCESS_TOKEN = SYNTHETIC_AUTHORIZATION.removeprefix("Bearer ")

# Written out by hand: every message the opening sends, in order.
EXPECTED_SENT: list[dict[str, Any]] = [
    {
        "type": "SETUP",
        "channel": 0,
        "keepaliveTimeout": 60,
        "acceptKeepaliveTimeout": 60,
        "version": f"greenrobin-stocks/{greenrobin_stocks.__version__}",
    },
    {"type": "AUTH", "channel": 0, "token": messages.STREAM_TOKEN},
    {
        "type": "MD_SETUP",
        "enable_heartbeat_timestamp": False,
        "enable_logging_raw_incoming_message": False,
        "enable_subscription_debugging": False,
    },
    {
        "type": "CHANNEL_REQUEST",
        "channel": 1,
        "service": "FEED",
        "parameters": {"contract": "AUTO"},
    },
    {"type": "FEED_SETUP", "channel": 1, "acceptAggregationPeriod": 0.25},
    {
        "type": "FEED_SETUP",
        "channel": 1,
        "acceptEventFields": {
            "Quote": [
                "eventType",
                "eventSymbol",
                "bidPrice",
                "bidSize",
                "bidTime",
                "askPrice",
                "askSize",
                "askTime",
            ]
        },
    },
    {
        "type": "FEED_SUBSCRIPTION",
        "channel": 1,
        "reset": True,
        "add": [{"type": "Quote", "symbol": "AAPL"}, {"type": "Quote", "symbol": "MSFT"}],
    },
]


def sent(subscriber: Subscriber) -> list[dict[str, Any]]:
    """Every message the client sent on the connection, parsed."""
    return [json.loads(message) for message in subscriber.stream.sent]


def subscriptions(subscriber: Subscriber) -> list[dict[str, Any]]:
    return [m for m in sent(subscriber) if m["type"] == "FEED_SUBSCRIPTION"]


def requested(subscriber: Subscriber) -> list[str]:
    """Every request the suite mock received, as ``METHOD URL`` without the query."""
    return [
        f"{c.request.method} {c.request.url.copy_with(query=None)}" for c in subscriber.http.calls
    ]


# One connection, the exact messages, the subscription once


def test_the_opening_sends_sd5s_messages_exactly_and_in_order(subscriber: Subscriber):
    subscriber.prepare()

    subscriber.subscribe()

    assert sent(subscriber) == EXPECTED_SENT
    assert len(subscriber.stream.openings) == 1


def test_the_call_returns_once_the_subscription_is_sent_without_awaiting_a_reply(
    subscriber: Subscriber,
):
    # GIVEN a server that sends only the handshake: no reply to the subscription
    subscriber.prepare()

    subscriber.subscribe()

    assert subscriptions(subscriber) == [EXPECTED_SENT[-1]]


# The fixed address, the access token only there


def test_the_stream_opens_at_c2s_fixed_address_never_the_answers_wss_url(subscriber: Subscriber):
    answer = messages.token_answer()
    answer["data"]["data"]["wss_url"] = "wss://elsewhere.example.test/legend/"
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=answer)
    subscriber.stream.text(*messages.HANDSHAKE)

    subscriber.subscribe()

    (opening,) = subscriber.stream.openings
    assert str(opening.url) == messages.STREAM_URL
    assert {c.request.url.host for c in subscriber.http.calls} == {"api.robinhood.com"}


# The route: the transport of the client's other calls, proxies included

PROXY = "http://127.0.0.1:9"
HTTP_URL = "http://api.robinhood.com/"
NewState = Callable[[None], ClientState]


@pytest.fixture
def no_proxy_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.lower().endswith("_proxy"):
            monkeypatch.delenv(name)


def route(http: httpx2.Client | httpx2.AsyncClient, url: str) -> object:
    """The transport ``http`` sends ``url`` through, a proxy's when one is mounted for it."""
    return http._transport_for_url(httpx2.URL(url))  # pyright: ignore[reportPrivateUsage] -- httpx2 has no public view of the transport a URL selects


@pytest.mark.usefixtures("no_proxy_environment")
@pytest.mark.parametrize("new_state", [new_sync_state, new_async_state], ids=["sync", "async"])
@pytest.mark.parametrize(
    "environment",
    [
        pytest.param({}, id="none"),
        pytest.param({"HTTPS_PROXY": PROXY}, id="https-proxy"),
        pytest.param({"HTTP_PROXY": PROXY}, id="http-proxy"),
        pytest.param({"HTTPS_PROXY": PROXY, "NO_PROXY": "api.robinhood.com"}, id="no-proxy-host"),
        pytest.param({"HTTPS_PROXY": PROXY, "NO_PROXY": "*"}, id="no-proxy-all"),
        pytest.param({"ALL_PROXY": PROXY}, id="all-proxy"),
        pytest.param({"ALL_PROXY": "http://127.0.0.1:8", "HTTPS_PROXY": PROXY}, id="all-and-https"),
    ],
)
def test_the_upgrade_takes_the_transport_of_the_clients_https_calls(
    new_state: NewState, environment: dict[str, str], monkeypatch: pytest.MonkeyPatch
):
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    http = new_state(None).http

    assert route(http, protocol.STREAM_URL) is route(http, protocol.TOKEN_URL)


@pytest.mark.usefixtures("no_proxy_environment")
@pytest.mark.parametrize("new_state", [new_sync_state, new_async_state], ids=["sync", "async"])
def test_an_https_proxy_in_the_environment_carries_the_upgrade_and_none_leaves_it_direct(
    new_state: NewState, monkeypatch: pytest.MonkeyPatch
):
    direct = new_state(None).http
    monkeypatch.setenv("HTTPS_PROXY", PROXY)
    proxied = new_state(None).http

    assert route(direct, protocol.STREAM_URL) is route(direct, HTTP_URL)
    assert route(proxied, protocol.STREAM_URL) is not route(proxied, HTTP_URL)


@pytest.mark.usefixtures("no_proxy_environment")
@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda: httpx2.Client(proxy=PROXY), id="sync-proxy"),
        pytest.param(lambda: httpx2.AsyncClient(proxy=PROXY), id="async-proxy"),
        pytest.param(
            lambda: httpx2.Client(mounts={"https://": httpx2.HTTPTransport(proxy=PROXY)}),
            id="sync-https-mount",
        ),
        pytest.param(
            lambda: httpx2.AsyncClient(mounts={"https://": httpx2.AsyncHTTPTransport(proxy=PROXY)}),
            id="async-https-mount",
        ),
    ],
)
def test_a_callers_client_sends_the_upgrade_through_its_https_proxy(
    build: Callable[[], httpx2.Client | httpx2.AsyncClient],
):
    http = build()

    assert route(http, protocol.STREAM_URL) is route(http, protocol.TOKEN_URL)


def test_the_stream_token_is_read_with_a_new_session_id_and_sent_in_auth(subscriber: Subscriber):
    subscriber.prepare()

    subscriber.subscribe()

    reads = [c.request for c in subscriber.http.calls if c.request.url.path.endswith("/token/v1/")]
    assert len(reads) == 1
    params = dict(reads[0].url.params)
    assert set(params) == {"session_id", "session_type"}
    assert UUID.match(params["session_id"])
    assert params["session_type"] == "blackwidow"
    assert reads[0].headers["Authorization"] == SYNTHETIC_AUTHORIZATION
    assert sent(subscriber)[1] == {"type": "AUTH", "channel": 0, "token": messages.STREAM_TOKEN}


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"status": "SUCCESS"}, id="no-data"),
        pytest.param({"data": {"data": {"wss_url": messages.WSS_URL}}}, id="no-token"),
        pytest.param(messages.token_answer(None), id="null-token"),
        pytest.param(messages.token_answer(""), id="empty-token"),
    ],
)
def test_a_missing_stream_token_raises_naming_the_field_and_opens_nothing(
    subscriber: Subscriber, answer: object
):
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=answer)

    with pytest.raises(IncompleteResponseError) as excinfo:
        subscriber.subscribe()

    assert excinfo.value.field == "data.data.token"
    assert str(excinfo.value) == f"Robinhood's answer has no data.data.token; {ANSWER_CLAUSE}"
    assert subscriber.stream.openings == []


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        pytest.param(
            ["not", "an", "object"], "stream token answer: expected a JSON object", id="answer"
        ),
        pytest.param(
            {"data": ["not", "an", "object"]},
            "stream token answer.data: expected a JSON object",
            id="data",
        ),
        pytest.param(
            {"data": {"data": "not an object"}},
            "stream token answer.data.data: expected a JSON object",
            id="inner-data",
        ),
        pytest.param(
            messages.token_answer(12345),
            "stream token answer.data.data.token: expected a string",
            id="token-not-text",
        ),
    ],
)
def test_a_stream_token_answer_of_the_wrong_kind_raises_unreadable_and_opens_nothing(
    subscriber: Subscriber, answer: object, message: str
):
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=answer)

    with pytest.raises(UnreadableFieldError) as excinfo:
        subscriber.subscribe()

    assert str(excinfo.value) == f"{message}; {ANSWER_CLAUSE}"
    assert subscriber.stream.openings == []


# The symbol set


def test_symbols_are_trimmed_upper_cased_and_subscribed_once_in_first_asked_order(
    subscriber: Subscriber,
):
    subscriber.prepare(("AAPL", "MSFT"))

    subscriber.subscribe(["aapl", " MSFT", "AAPL"])

    assert subscriptions(subscriber)[0]["add"] == [
        {"type": "Quote", "symbol": "AAPL"},
        {"type": "Quote", "symbol": "MSFT"},
    ]
    assert subscriber.http.calls[0].request.url.params["symbols"] == "AAPL,MSFT"


def test_one_str_is_one_symbol(subscriber: Subscriber):
    subscriber.prepare(("AAPL",))

    subscriber.subscribe(" aapl ")

    assert subscriptions(subscriber)[0]["add"] == [{"type": "Quote", "symbol": "AAPL"}]


def test_a_share_class_symbol_is_subscribed_as_the_stream_spells_it(subscriber: Subscriber):
    # GIVEN the lookup knows BRK.B and AAPL
    subscriber.prepare(("BRK.B", "AAPL"))

    # WHEN the caller subscribes both in Robinhood's spelling
    subscriber.subscribe(["brk.b", "AAPL"])

    # THEN the lookup asks for BRK.B, and the subscription names it BRK/B and AAPL as asked
    assert subscriber.http.calls[0].request.url.params["symbols"] == "BRK.B,AAPL"
    assert subscriptions(subscriber)[0]["add"] == [
        {"type": "Quote", "symbol": "BRK/B"},
        {"type": "Quote", "symbol": "AAPL"},
    ]


@pytest.mark.parametrize(
    ("input_symbols", "error", "match"),
    [
        pytest.param(
            [],
            ValueError,
            "^input_symbols must not be empty$",
            id="empty",
        ),
        pytest.param((), ValueError, "^input_symbols must not be empty$", id="empty-tuple"),
        pytest.param(
            iter(()), ValueError, "^input_symbols must not be empty$", id="empty-iterator"
        ),
        pytest.param(
            ["AAPL", " "],
            ValueError,
            r"input_symbols\[1\] must not be empty or blank",
            id="blank-item",
        ),
        pytest.param("  ", ValueError, "input_symbols must not be empty or blank", id="blank-str"),
        pytest.param(
            ["AAPL", "BRK,B"], ValueError, r"input_symbols\[1\] holds a comma", id="comma"
        ),
        pytest.param(
            ["AAPL", 5], TypeError, r"input_symbols\[1\] must be a str, not int", id="not-a-str"
        ),
        pytest.param(
            5, TypeError, "input_symbols must be a str or an iterable of str", id="not-iterable"
        ),
    ],
)
def test_a_bad_or_empty_set_raises_before_anything_is_sent(
    subscriber: Subscriber, input_symbols: object, error: type[Exception], match: str
):
    with pytest.raises(error, match=match):
        subscriber.subscribe(input_symbols)

    assert subscriber.http.calls == []
    assert subscriber.stream.openings == []


def test_a_large_set_goes_in_one_subscription_with_no_size_check(subscriber: Subscriber):
    # GIVEN more symbols than any limit a stream might have; none is known
    symbols = tuple(f"S{index:04d}" for index in range(1000))
    subscriber.prepare(symbols)

    subscriber.subscribe(symbols)

    (subscription,) = subscriptions(subscriber)
    assert [entry["symbol"] for entry in subscription["add"]] == list(symbols)
    assert len(subscriber.stream.openings) == 1


# Unknown symbols and lookup failures open nothing


def test_unknown_symbols_raise_naming_every_one_in_order_and_open_nothing(subscriber: Subscriber):
    symbols = ("ZZZZ", "AAPL", "YYYY")
    subscriber.prepare(symbols, unknown=("ZZZZ", "YYYY"))

    with pytest.raises(UnknownSymbolError) as excinfo:
        subscriber.subscribe(symbols)

    error = excinfo.value
    assert isinstance(error, UnknownQuoteSymbolsError)
    assert (error.symbols, error.symbol) == (("ZZZZ", "YYYY"), "ZZZZ")
    assert str(error) == "Robinhood doesn't know the symbols 'ZZZZ', 'YYYY'; nothing was subscribed"
    assert requested(subscriber) == [f"GET {messages.QUOTES_URL}"]
    assert subscriber.stream.openings == []


def test_symbols_robinhood_reports_inactive_raise_as_unknown(subscriber: Subscriber):
    subscriber.http.get(
        messages.QUOTES_URL, status=400, json={"inactive_instruments": ["synthetic"]}
    )

    with pytest.raises(UnknownQuoteSymbolsError) as excinfo:
        subscriber.subscribe()

    assert excinfo.value.symbols == messages.SYMBOLS
    assert subscriber.stream.openings == []


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        pytest.param(
            {"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError, id="refused"
        ),
        pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
        pytest.param({"json": {"results": "not a list"}}, UnexpectedResponseError, id="malformed"),
    ],
)
def test_a_failed_lookup_passes_its_exception_through_and_opens_nothing(
    subscriber: Subscriber, reply: dict[str, Any], error: type[Exception]
):
    subscriber.http.get(messages.QUOTES_URL, **reply)

    with pytest.raises(error):
        subscriber.subscribe()

    assert requested(subscriber) == [f"GET {messages.QUOTES_URL}"]
    assert subscriber.stream.openings == []


def test_a_client_not_logged_in_raises_and_sends_nothing(subscriber: Subscriber):
    subscriber.state.set_logged_in(False)

    with pytest.raises(
        LoginRequiredError, match=r"stream_quotes needs a logged-in client: call login\(\) first"
    ):
        subscriber.subscribe()

    assert subscriber.http.calls == []
    assert subscriber.stream.openings == []


# The opening goes through the caller's httpx2 client, labelled


def test_the_opening_goes_through_the_callers_httpx2_client_and_its_hooks(subscriber: Subscriber):
    # GIVEN the caller's httpx2 client (build_client passes it as http_client=) with a hook
    seen: list[httpx2.Request] = []
    http = subscriber.state.http
    if isinstance(http, httpx2.AsyncClient):

        async def record_async(request: httpx2.Request) -> None:
            seen.append(request)

        http.event_hooks["request"].append(record_async)
    else:
        http.event_hooks["request"].append(seen.append)
    subscriber.prepare()

    subscriber.subscribe()

    upgrades = [r for r in seen if r.headers.get("Upgrade") == "websocket"]
    assert [str(r.url) for r in upgrades] == [messages.STREAM_URL]


def test_the_upgrade_carries_the_user_agent_and_presents_the_session_as_c2_records(
    subscriber: Subscriber,
):
    subscriber.prepare()

    subscriber.subscribe()

    (opening,) = subscriber.stream.openings
    assert opening.headers["User-Agent"] == USER_AGENT
    assert opening.method == "GET"
    assert subscriber.stream.subprotocols == [("bearer", ACCESS_TOKEN)]


def test_the_session_hook_runs_before_the_upgrade_so_a_renewed_token_is_offered(
    subscriber: Subscriber,
):
    # GIVEN a session hook that renews the access token before each request
    hook = RecordingHook(subscriber.http, before=renew)
    install_session_hook(subscriber.state, hook)
    subscriber.prepare()

    subscriber.subscribe()

    renewed = RENEWED_AUTHORIZATION.removeprefix("Bearer ")
    assert subscriber.stream.subprotocols == [("bearer", renewed)]
    assert subscriber.stream.openings[0].headers["Authorization"] == RENEWED_AUTHORIZATION
    # Before the lookup, before the token read and before the upgrade.
    assert [name for name, _ in hook.records] == ["before", "before", "before"]


# Refused openings


@pytest.mark.parametrize("status", [403, 404, 500])
def test_a_refused_opening_raises_with_the_status_and_the_body(subscriber: Subscriber, status: int):
    subscriber.prepare()
    subscriber.stream.refuse(status, json={"detail": "synthetic refusal"})

    with pytest.raises(RequestRefusedError) as excinfo:
        subscriber.subscribe()

    assert (excinfo.value.status, excinfo.value.body) == (status, {"detail": "synthetic refusal"})
    assert subscriber.stream.sent == []
    assert subscriber.quotes is None


def test_a_success_status_other_than_101_raises_an_unexpected_answer(subscriber: Subscriber):
    subscriber.prepare()
    subscriber.stream.refuse(200, json={"detail": "synthetic"})

    with pytest.raises(
        UnexpectedResponseError, match="Robinhood didn't switch the connection to a WebSocket"
    ):
        subscriber.subscribe()


def test_a_401_opening_refreshes_once_and_opens_once_more(subscriber: Subscriber):
    # GIVEN an opening answered 401 whose session hook renews and lets the next one open
    stream = subscriber.stream

    def renew_and_accept(state: ClientState) -> Routine[None]:
        stream._refusal = None  # pyright: ignore[reportPrivateUsage] -- the server now accepts
        yield from renew(state)

    hook = RecordingHook(subscriber.http, unauthorized=renew_and_accept)
    install_session_hook(subscriber.state, hook)
    subscriber.prepare()
    stream.refuse(401)

    subscriber.subscribe()

    assert [name for name, _ in hook.records].count("401") == 1
    renewed = RENEWED_AUTHORIZATION.removeprefix("Bearer ")
    assert stream.subprotocols == [("bearer", ACCESS_TOKEN), ("bearer", renewed)]
    assert len(subscriptions(subscriber)) == 1
    quotes = subscriber.quotes
    assert quotes is not None
    # The token masked in what Robinhood sends is the one the connection opened with.
    assert quotes._feed.subscription.access_token == renewed


def test_a_second_401_raises_with_no_third_opening(subscriber: Subscriber):
    hook = RecordingHook(subscriber.http, unauthorized=renew)
    install_session_hook(subscriber.state, hook)
    subscriber.prepare()
    subscriber.stream.refuse(401)

    with pytest.raises(RequestRefusedError) as excinfo:
        subscriber.subscribe()

    assert excinfo.value.status == 401
    assert len(subscriber.stream.openings) == 2
    assert [name for name, _ in hook.records].count("401") == 1


# The GET retry on the upgrade; the subscription is never resent


@pytest.mark.parametrize("status", [429, 503])
def test_a_429_or_503_opening_is_retried_as_any_get_then_raises(
    subscriber: Subscriber, status: int
):
    subscriber.prepare()
    subscriber.stream.refuse(status)

    with pytest.raises(RetryLaterError) as excinfo:
        subscriber.subscribe()

    assert excinfo.value.status == status
    # Sent once and retried max_retries (3) times, waiting the backoff on the client's clock.
    assert len(subscriber.stream.openings) == 4
    assert sum(subscriber.clock.waits) == pytest.approx(1 + 2 + 4)
    assert subscriber.stream.sent == []


def test_a_client_with_no_retries_opens_once_on_a_503(subscriber: Subscriber):
    subscriber.state.get(RequestSettings).max_retries = 0
    subscriber.prepare()
    subscriber.stream.refuse(503)

    with pytest.raises(RetryLaterError):
        subscriber.subscribe()

    assert len(subscriber.stream.openings) == 1


def test_a_retried_opening_that_then_opens_sends_the_subscription_once(subscriber: Subscriber):
    # GIVEN a 503 the backoff's first wait outlasts: the server accepts once the clock moved
    stream = subscriber.stream
    clock = subscriber.clock
    started = clock.now()
    original_sleep = clock.sleep

    def sleep_then_accept(seconds: float) -> None:
        original_sleep(seconds)
        if clock.now() - started >= 1:
            stream._refusal = None  # pyright: ignore[reportPrivateUsage] -- the server recovered

    async def asleep_then_accept(seconds: float) -> None:
        sleep_then_accept(seconds)

    clock.sleep = sleep_then_accept  # type: ignore[method-assign]
    clock.asleep = asleep_then_accept  # type: ignore[method-assign]
    subscriber.prepare()
    stream.refuse(503)

    subscriber.subscribe()

    assert len(stream.openings) == 2
    assert len(subscriptions(subscriber)) == 1


# Transport failures of the upgrade itself, mapped as the request path maps them


@pytest.mark.parametrize(
    ("failure", "error", "words"),
    [
        pytest.param(
            httpx2.ConnectTimeout("synthetic"),
            RequestTimeoutError,
            "the connection wasn't made within the timeout",
            id="timeout",
        ),
        pytest.param(
            httpx2.ConnectError("synthetic"),
            ConnectionFailedError,
            "the connection couldn't be made",
            id="connect",
        ),
    ],
)
def test_a_transport_failure_of_the_upgrade_raises_the_request_paths_exception_unchained(
    subscriber: Subscriber, failure: Exception, error: type[Exception], words: str
):
    http = subscriber.state.http

    def refuse_upgrades(request: httpx2.Request) -> None:
        if request.headers.get("Upgrade") == "websocket":
            raise failure

    if isinstance(http, httpx2.AsyncClient):

        async def refuse_async(request: httpx2.Request) -> None:
            refuse_upgrades(request)

        http.event_hooks["request"].append(refuse_async)
    else:
        http.event_hooks["request"].append(refuse_upgrades)
    subscriber.prepare()

    with pytest.raises(error) as excinfo:
        subscriber.subscribe()

    assert str(excinfo.value).endswith(f": {words}")
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__context__ is None


# The opening bound: the handshake within the client's read bound


def test_a_handshake_not_authorized_within_the_read_bound_times_out_and_closes(
    subscriber: Subscriber,
):
    # GIVEN a server that sends its initial state and nothing else, and a 5 s bound
    subscriber.state.get(RequestSettings).timeout = 5.0
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=messages.token_answer())
    subscriber.stream.text(messages.UNAUTHORIZED)
    started = subscriber.clock.now()

    with pytest.raises(RequestTimeoutError, match="the stream didn't open within the timeout"):
        subscriber.subscribe()

    assert subscriber.clock.now() - started == pytest.approx(5.0)
    assert subscriber.stream.client_close == (1000, "")
    assert subscriptions(subscriber) == []


def test_a_channel_not_opened_within_the_default_read_bound_times_out(subscriber: Subscriber):
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=messages.token_answer())
    subscriber.stream.text(messages.UNAUTHORIZED, messages.AUTHORIZED, messages.FEED_CONFIG)
    started = subscriber.clock.now()

    with pytest.raises(RequestTimeoutError):
        subscriber.subscribe()

    assert subscriber.clock.now() - started == pytest.approx(30.0)
    assert subscriber.stream.client_close == (1000, "")
    assert [m["type"] for m in sent(subscriber)][-1] == "CHANNEL_REQUEST"


def test_messages_of_other_kinds_during_the_opening_are_waited_past_and_dropped(
    subscriber: Subscriber,
):
    # GIVEN a handshake interleaved with other kinds, a quote among them
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=messages.token_answer())
    subscriber.stream.text(
        messages.UNAUTHORIZED,
        messages.text({"type": "SOMETHING_NEW", "channel": 0}),
        messages.KEEPALIVE,
        messages.AUTHORIZED,
        messages.feed_data(messages.quote("AAPL", bidPrice=1)),
        messages.FEED_CONFIG,
        messages.text({"type": "CHANNEL_OPENED", "channel": 3}),
        messages.CHANNEL_OPENED,
        messages.feed_data(messages.quote("MSFT", bidPrice=2)),
    )

    subscriber.subscribe()

    assert len(subscriptions(subscriber)) == 1
    update = subscriber.next_update()
    assert update is not None
    assert update.symbol == "MSFT"


def test_a_connection_lost_during_the_opening_raises_connection_failed(subscriber: Subscriber):
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=messages.token_answer())
    subscriber.stream.text(messages.UNAUTHORIZED)
    subscriber.stream.fail()

    with pytest.raises(ConnectionFailedError) as excinfo:
        subscriber.subscribe()

    assert str(excinfo.value).endswith(": the connection was lost")
    # The open stream's end names the same failure in the same words.
    lost_end = str(QuoteStreamEndedError("lost")).removeprefix("the quote stream ended: ")
    assert str(excinfo.value).endswith(f": {lost_end}")
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__context__ is None


# The upgrade's records: the request path's, from its logger


def test_the_upgrade_logs_the_request_paths_records_with_the_redacted_url(
    subscriber: Subscriber, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    install_session_hook(subscriber.state, RecordingHook(subscriber.http))
    subscriber.prepare()
    subscriber.stream.refuse(401)

    with pytest.raises(RequestRefusedError):
        subscriber.subscribe()

    url = "https://api.robinhood.com/marketdata/streaming/legend/v2/"
    records = [
        (r.levelno, r.getMessage())
        for r in caplog.records
        if r.name == "greenrobin_stocks._request.attempt" and url in r.getMessage()
    ]
    assert records == [
        (logging.DEBUG, f"Sent GET {url}: status 401"),
        (logging.INFO, f"Sending GET {url} once more after the session hook"),
        (logging.DEBUG, f"Sent GET {url}: status 401"),
    ]


def test_an_opening_retry_and_a_failed_upgrade_are_logged(
    subscriber: Subscriber, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    subscriber.state.get(RequestSettings).max_retries = 1
    subscriber.prepare()
    subscriber.stream.refuse(503)

    with pytest.raises(RetryLaterError):
        subscriber.subscribe()

    url = "https://api.robinhood.com/marketdata/streaming/legend/v2/"
    records = [
        (r.levelno, r.getMessage())
        for r in caplog.records
        if r.name == "greenrobin_stocks._request.attempt" and url in r.getMessage()
    ]
    assert records == [
        (logging.DEBUG, f"Sent GET {url}: status 503"),
        (logging.INFO, f"Retrying GET {url} after status 503: waiting 1 s before send 2"),
        (logging.DEBUG, f"Sent GET {url}: status 503"),
    ]
    assert max(r.levelno for r in caplog.records) <= logging.INFO


# An end during the handshake raises and closes, nothing subscribed


@pytest.mark.parametrize(
    ("script", "how"),
    [
        pytest.param(
            (messages.UNAUTHORIZED, messages.error("UNAUTHORIZED", "synthetic")),
            "refused",
            id="error",
        ),
        pytest.param(
            (messages.AUTHORIZED, messages.CHANNEL_CLOSED), "robinhood", id="channel-closed"
        ),
        pytest.param((messages.UNAUTHORIZED, "not json"), "unreadable", id="unreadable"),
        pytest.param(
            (messages.UNAUTHORIZED, messages.HUGE_IN_SETUP), "unreadable", id="huge-exponent"
        ),
        pytest.param(
            (messages.AUTHORIZED, messages.HUGE_BID_PRICE),
            "unreadable",
            id="huge-exponent-bid-price",
        ),
    ],
)
def test_an_end_during_the_opening_raises_and_closes(
    subscriber: Subscriber, script: tuple[str, ...], how: str
):
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=messages.token_answer())
    subscriber.stream.text(*script)

    with pytest.raises(QuoteStreamEndedError) as excinfo:
        subscriber.subscribe()

    assert excinfo.value.how == how
    assert subscriber.stream.client_close == (1000, "")
    assert subscriptions(subscriber) == []
    assert subscriber.quotes is None


def test_a_binary_message_during_the_opening_raises_ended_unreadable_and_closes(
    subscriber: Subscriber,
):
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=messages.token_answer())
    subscriber.stream.text(messages.UNAUTHORIZED)
    subscriber.stream.binary(b"\x00\x01")

    with pytest.raises(QuoteStreamEndedError) as excinfo:
        subscriber.subscribe()

    assert excinfo.value.how == "unreadable"
    assert excinfo.value.__context__ is None
    assert subscriber.stream.client_close == (1000, "")
    assert subscriptions(subscriber) == []
    assert subscriber.quotes is None


def test_a_server_close_during_the_opening_raises_ended_with_its_code(subscriber: Subscriber):
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=messages.token_answer())
    subscriber.stream.text(messages.UNAUTHORIZED)
    subscriber.stream.close(1008, f"policy: {messages.STREAM_TOKEN}")

    with pytest.raises(QuoteStreamEndedError) as excinfo:
        subscriber.subscribe()

    error = excinfo.value
    assert (error.how, error.code, error.reason) == ("robinhood", 1008, "policy: ***REDACTED***")
    assert error.__context__ is None
    assert subscriptions(subscriber) == []


@pytest.mark.parametrize(
    ("end", "at_opening", "after"),
    [
        pytest.param("close", QuoteStreamEndedError, QuoteStreamEndedError, id="closed"),
        pytest.param("fail", ConnectionFailedError, QuoteStreamEndedError, id="lost"),
    ],
)
def test_an_end_met_while_the_client_still_sends_its_subscription_raises_that_end(
    subscriber: Subscriber, end: str, at_opening: type[Exception], after: type[Exception]
):
    # GIVEN a server that ends the connection right after opening the channel, while the
    # client still sends its FEED_SETUPs and subscription
    subscriber.prepare()
    if end == "close":
        subscriber.stream.close(1001, "going away")
    else:
        subscriber.stream.fail()

    # WHEN the client subscribes: a send that meets the end fails, and the end is raised;
    # a Client's reader thread may see the end only after the sends, so its stream raises it
    try:
        subscriber.subscribe()
    except at_opening:
        raised_by_the_call = True
    else:
        raised_by_the_call = False
        with pytest.raises(after):
            subscriber.next_update()

    # THEN an AsyncClient, whose reader runs between its sends, always meets it in the call
    if subscriber.kind == "AsyncClient":
        assert raised_by_the_call
    assert len(subscriber.stream.openings) == 1
