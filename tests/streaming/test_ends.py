"""How a stream ends without the caller stopping it, on both clients.

Every end raises from the iteration after closing the connection, and nothing is opened
again: each case counts one opening and one ``FEED_SUBSCRIPTION``. Every bound runs on a
fake clock: ``FakeClock`` ends a silent wait at once at its bound, and ``HeartbeatClock``
has the server send scripted messages at scripted times.
"""

import json

import pytest
from httpx2.websockets import WebSocketNetworkError

from greenrobin_stocks import QuoteStreamEndedError, QuoteStreamTimeoutError
from tests.harness import SYNTHETIC_AUTHORIZATION
from tests.streaming import messages
from tests.streaming.conftest import Subscriber

pytestmark = pytest.mark.unit

ACCESS_TOKEN = SYNTHETIC_AUTHORIZATION.removeprefix("Bearer ")
REPORT = (
    "Robinhood may have changed its API: report it at "
    "https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)
H = 60
SILENT = 150
MESSAGE_BOUND = 1024 * 1024
# Nested past the decoder's depth on Python 3.11 to 3.13, well under the message bound.
DEEP = '{"type": "FEED_DATA", "channel": 1, "data": ' + "[" * 20_000 + "]" * 20_000 + "}"


def decodes(text: str) -> bool:
    try:
        json.loads(text)
    except RecursionError:
        return False
    return True


def opened(subscriber: Subscriber, *after: str) -> float:
    """Subscribe with ``after`` scripted to follow the opening; return when it opened."""
    subscriber.prepare()
    subscriber.stream.text(*after)
    subscriber.subscribe()
    return subscriber.clock.now()


def sent_types(subscriber: Subscriber) -> list[str]:
    return [json.loads(message)["type"] for message in subscriber.stream.sent]


def assert_closed_and_never_reopened(subscriber: Subscriber) -> None:
    assert subscriber.stream.client_close == (1000, "")
    assert len(subscriber.stream.openings) == 1
    assert sent_types(subscriber).count("FEED_SUBSCRIPTION") == 1
    assert subscriber.next_update() is None


def ended(subscriber: Subscriber) -> QuoteStreamEndedError:
    with pytest.raises(QuoteStreamEndedError) as excinfo:
        subscriber.next_update()
    return excinfo.value


# Robinhood's end


def test_robinhoods_close_raises_ended_with_its_code_and_masked_reason(subscriber: Subscriber):
    opened(subscriber, messages.feed_data(messages.quote("AAPL", bidPrice=1)))
    subscriber.stream.close(
        1011, f"server going away; token {ACCESS_TOKEN} and {messages.STREAM_TOKEN}"
    )
    (update,) = subscriber.take(1)

    error = ended(subscriber)

    assert update.symbol == "AAPL"
    assert (error.how, error.code) == ("robinhood", 1011)
    assert error.reason == "server going away; token ***REDACTED*** and ***REDACTED***"
    assert str(error) == "the quote stream ended: Robinhood ended it, close code 1011"
    assert error.args == (str(error),)
    assert error.__cause__ is None
    assert error.__context__ is None
    assert len(subscriber.stream.openings) == 1
    assert subscriber.next_update() is None


def test_a_closed_channel_raises_ended_by_robinhood(subscriber: Subscriber):
    opened(subscriber, messages.CHANNEL_CLOSED)

    error = ended(subscriber)

    assert (error.how, error.code, error.reason) == ("robinhood", None, "")
    assert str(error) == "the quote stream ended: Robinhood ended it"
    assert_closed_and_never_reopened(subscriber)


def test_the_end_raises_even_after_updates_were_given(subscriber: Subscriber):
    opened(
        subscriber,
        messages.feed_data(messages.quote("AAPL", bidPrice=1), messages.quote("MSFT", bidPrice=2)),
        messages.CHANNEL_CLOSED,
    )

    first, second = subscriber.take(2)

    assert (first.symbol, second.symbol) == ("AAPL", "MSFT")
    assert ended(subscriber).how == "robinhood"
    assert_closed_and_never_reopened(subscriber)


@pytest.mark.parametrize(
    ("message", "reason", "shown"),
    [
        pytest.param(
            messages.error("BAD_ACTION", "synthetic refusal"),
            "BAD_ACTION: synthetic refusal",
            "BAD_ACTION",
            id="error-with-message",
        ),
        pytest.param(
            messages.text({"type": "ERROR", "channel": 0, "error": "TIMEOUT"}),
            "TIMEOUT",
            "TIMEOUT",
            id="error-without-message",
        ),
        pytest.param(
            messages.error("SOMETHING_ELSE", "synthetic"),
            "SOMETHING_ELSE: synthetic",
            "UNKNOWN",
            id="error-of-another-type",
        ),
        pytest.param(
            messages.text({"type": "ERROR", "channel": 0, "message": "synthetic refusal"}),
            "synthetic refusal",
            "UNKNOWN",
            id="error-without-type",
        ),
        pytest.param(
            messages.text({"type": "ERROR", "channel": 0}), "", "UNKNOWN", id="error-with-neither"
        ),
    ],
)
def test_a_refused_message_raises_ended_refused_with_its_error_type(
    subscriber: Subscriber, message: str, reason: str, shown: str
):
    opened(subscriber, message)

    error = ended(subscriber)

    assert (error.how, error.code, error.reason) == ("refused", None, reason)
    assert str(error) == f"the quote stream ended: Robinhood refused a message, error {shown}"
    assert_closed_and_never_reopened(subscriber)


@pytest.mark.parametrize(
    "message",
    [
        pytest.param("not json", id="not-json"),
        pytest.param("[1, 2]", id="not-an-object"),
        pytest.param('{"channel": 1}', id="no-type"),
        pytest.param('{"type": "FEED_DATA", "channel": 1, "data": {}}', id="data-not-a-list"),
        pytest.param(messages.HUGE_IN_SETUP, id="huge-exponent"),
        pytest.param(messages.HUGE_BID_PRICE, id="huge-exponent-bid-price"),
        pytest.param(
            DEEP,
            id="nested-too-deep",
            marks=pytest.mark.skipif(decodes(DEEP), reason="this Python's decoder goes this deep"),
        ),
    ],
)
def test_text_the_library_cant_read_raises_ended_unreadable(subscriber: Subscriber, message: str):
    opened(subscriber, message)

    error = ended(subscriber)

    assert error.how == "unreadable"
    assert str(error) == (
        f"the quote stream ended: Robinhood sent a message the library can't read; {REPORT}"
    )
    assert_closed_and_never_reopened(subscriber)


def test_a_binary_message_raises_ended_unreadable(subscriber: Subscriber):
    opened(subscriber)
    subscriber.stream.binary(b"\x00\x01")

    error = ended(subscriber)

    assert error.how == "unreadable"
    assert error.__cause__ is None
    assert error.__context__ is None
    assert_closed_and_never_reopened(subscriber)


# A message over the bound, which httpx2 closes on itself


def padded(size: int) -> str:
    """A ``FEED_DATA`` of exactly ``size`` bytes, one AAPL quote padded by an unknown key."""
    bare = messages.feed_data(messages.quote("AAPL", bidPrice=1, padding=""))
    return messages.feed_data(messages.quote("AAPL", bidPrice=1, padding="x" * (size - len(bare))))


def test_a_message_of_one_mebibyte_is_read(subscriber: Subscriber):
    opened(subscriber)
    subscriber.stream.text(padded(MESSAGE_BOUND))

    (update,) = subscriber.take(1)

    assert update.symbol == "AAPL"
    assert len(update.raw["padding"]) > 1_000_000


def test_a_message_over_one_mebibyte_raises_ended_oversized_not_robinhoods_end(
    subscriber: Subscriber,
):
    opened(subscriber)
    subscriber.stream.text(padded(MESSAGE_BOUND + 1), last=True)

    error = ended(subscriber)

    assert (error.how, error.code, error.reason) == ("oversized", None, "")
    assert str(error) == (
        f"the quote stream ended: Robinhood sent a message larger than the library reads; {REPORT}"
    )
    assert subscriber.stream.client_close == (1009, "Message too big")
    assert len(subscriber.stream.openings) == 1
    assert subscriber.next_update() is None


def test_robinhoods_own_close_with_code_1009_stays_robinhoods_end(subscriber: Subscriber):
    opened(subscriber)
    subscriber.stream.close(1009, "synthetic: subscription too large")

    error = ended(subscriber)

    assert (error.how, error.code) == ("robinhood", 1009)
    assert error.reason == "synthetic: subscription too large"


# A lost connection


def test_a_lost_connection_raises_ended_lost_with_the_transport_error_as_cause(
    subscriber: Subscriber,
):
    opened(subscriber, messages.feed_data(messages.quote("AAPL", bidPrice=1)))
    subscriber.stream.fail()
    subscriber.take(1)

    error = ended(subscriber)

    assert error.how == "lost"
    assert str(error) == "the quote stream ended: the connection was lost"
    assert isinstance(error.__cause__, WebSocketNetworkError)
    assert len(subscriber.stream.openings) == 1
    assert subscriber.next_update() is None


# The session's end


def test_an_unauthorized_after_the_call_raises_ended_by_the_session(subscriber: Subscriber):
    opened(subscriber, messages.UNAUTHORIZED)

    error = ended(subscriber)

    assert error.how == "session"
    assert str(error) == (
        "the quote stream ended: the session no longer authorizes the stream;"
        " subscribing again renews the session if Robinhood refuses its access token"
    )
    assert_closed_and_never_reopened(subscriber)


# The silent-stream bound and the client's keepalive


def test_a_silent_stream_raises_the_timeout_after_150_seconds_on_the_fake_clock(
    subscriber: Subscriber,
):
    started = opened(subscriber)

    with pytest.raises(QuoteStreamTimeoutError) as excinfo:
        subscriber.next_update()

    assert not isinstance(excinfo.value, QuoteStreamEndedError)
    assert excinfo.value.seconds == SILENT
    assert str(excinfo.value) == "the quote stream showed no sign of life for 150 seconds"
    assert subscriber.clock.now() - started == pytest.approx(SILENT)
    assert_closed_and_never_reopened(subscriber)


def test_a_caller_away_past_the_bound_gets_what_arrived_meanwhile_not_the_timeout(
    subscriber: Subscriber,
):
    # GIVEN an update that arrived while the caller spent longer than the bound elsewhere
    opened(subscriber, messages.feed_data(messages.quote("AAPL", bidPrice=1)))
    subscriber.clock.sleep(SILENT + 50)

    # WHEN the caller asks for the next update
    (update,) = subscriber.take(1)

    # THEN it gets the update, and the stream stays open
    assert update.symbol == "AAPL"
    assert subscriber.stream.client_close is None


def test_the_client_sends_keepalive_every_30_seconds_since_its_last_send(subscriber: Subscriber):
    # GIVEN server messages every 20 s, which don't reset the client's own keepalive
    opened(subscriber)
    subscriber.beat(
        (20, messages.KEEPALIVE),
        (40, messages.FEED_CONFIG),
        (60, messages.KEEPALIVE),
        (80, messages.KEEPALIVE),
        (100, messages.feed_data(messages.quote("AAPL", bidPrice=1))),
    )

    (update,) = subscriber.take(1)

    assert update.symbol == "AAPL"
    keepalives = [m for m in subscriber.stream.sent if json.loads(m)["type"] == "KEEPALIVE"]
    assert [json.loads(m) for m in keepalives] == [{"type": "KEEPALIVE", "channel": 0}] * 3


def test_a_keepalive_that_meets_the_end_raises_that_end_not_the_timeout(
    subscriber: Subscriber, monkeypatch: pytest.MonkeyPatch
):
    # GIVEN a server that closes the connection just as the client sends its keepalive
    opened(subscriber)
    quotes = subscriber.sync_quotes() if subscriber.kind == "Client" else subscriber.async_quotes()
    connection = quotes._feed.subscription.owner.connection
    tried: list[str] = []

    def end_before(message: str) -> None:
        tried.append(json.loads(message)["type"])
        subscriber.stream.close(1001, "going away")
        raise WebSocketNetworkError

    async def aend_before(message: str) -> None:
        end_before(message)

    monkeypatch.setattr(
        connection, "send", end_before if subscriber.kind == "Client" else aend_before
    )

    # WHEN the caller waits for the next update
    error = ended(subscriber)

    # THEN the failed keepalive is passed over, and the next wait raises the close it met
    assert tried == ["KEEPALIVE"]
    assert (error.how, error.code) == ("robinhood", 1001)
    assert len(subscriber.stream.openings) == 1


def test_a_silent_stream_sends_four_keepalives_before_the_timeout(subscriber: Subscriber):
    opened(subscriber)

    with pytest.raises(QuoteStreamTimeoutError):
        subscriber.next_update()

    # At 30, 60, 90 and 120 seconds; at 150 the bound has passed.
    assert sent_types(subscriber).count("KEEPALIVE") == 4


# Keepalives alone keep the stream alive


def test_keepalives_alone_for_ten_times_h_raise_nothing(subscriber: Subscriber):
    # GIVEN a quiet market: a server keepalive every 140 s, within 2.5 x H of the one before
    started = opened(subscriber)
    beats = [(140.0 * n, messages.KEEPALIVE) for n in range(1, 6)]
    subscriber.beat(*beats, (10 * H + 120, messages.feed_data(messages.quote("MSFT", bidPrice=2))))

    # WHEN the caller waits for the next update
    (update,) = subscriber.take(1)

    # THEN nothing raised for more than 10 x H, and the first update is the late one
    assert update.symbol == "MSFT"
    assert subscriber.clock.now() - started == pytest.approx(10 * H + 120)
    assert subscriber.stream.client_close is None


def test_a_heartbeat_just_inside_the_bound_raises_nothing(subscriber: Subscriber):
    started = opened(subscriber)
    subscriber.beat(
        (SILENT - 0.5, messages.KEEPALIVE),
        (2 * SILENT - 1, messages.feed_data(messages.quote("AAPL", bidPrice=3))),
    )

    (update,) = subscriber.take(1)

    assert update.symbol == "AAPL"
    assert subscriber.clock.now() - started == pytest.approx(2 * SILENT - 1)


def test_a_heartbeat_just_after_the_bound_is_too_late(subscriber: Subscriber):
    opened(subscriber)
    subscriber.beat((SILENT + 0.5, messages.KEEPALIVE))

    with pytest.raises(QuoteStreamTimeoutError):
        subscriber.next_update()

    assert subscriber.stream.client_close == (1000, "")
