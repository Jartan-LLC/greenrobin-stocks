"""The leak check over the subscription, on both clients.

The planted access token rides in the client's ``Authorization`` (so in the upgrade's
subprotocols), the planted stream token in the token read's answer (so in ``AUTH``), and
the rest of the planted set inside the stream's messages. Every record of every logger at
every level, and every exception the cases raise, goes through ``leak_check``. Each case
also shows the planted values did travel, so the check had something to find.
"""

import logging
from collections.abc import Callable

import pytest

from greenrobin_stocks import (
    QuoteStreamEndedError,
    QuoteStreamTimeoutError,
    RequestRefusedError,
    UnreadableFieldError,
)
from greenrobin_stocks._streaming import protocol
from tests.request.leak_check import leak_check
from tests.request.support import (
    PLANTED,
    PLANTED_ACCESS_TOKEN,
    PLANTED_ACCOUNT_NUMBER,
    PLANTED_DEVICE_TOKEN,
    PLANTED_PASSWORD,
)
from tests.streaming import messages
from tests.streaming.conftest import Subscriber

pytestmark = pytest.mark.unit

PLANTED_STREAM_TOKEN = "stk-Wm5Hc3"  # noqa: S105 -- synthetic
ALL_PLANTED = (*PLANTED, PLANTED_STREAM_TOKEN)


def plant_session(subscriber: Subscriber) -> None:
    """Put the planted access token on the client and the planted stream token in the read."""
    subscriber.state.set_header("Authorization", f"Bearer {PLANTED_ACCESS_TOKEN}")
    subscriber.http.get(messages.QUOTES_URL, json=messages.quotes_answer(messages.SYMBOLS))
    subscriber.http.get(messages.TOKEN_URL, json=messages.token_answer(PLANTED_STREAM_TOKEN))


def assert_credentials_travelled(subscriber: Subscriber) -> None:
    assert subscriber.stream.subprotocols[0] == ("bearer", PLANTED_ACCESS_TOKEN)
    assert any(PLANTED_STREAM_TOKEN in message for message in subscriber.stream.sent)


def test_the_opening_and_messages_carrying_planted_values_leak_nothing(subscriber: Subscriber):
    plant_session(subscriber)
    subscriber.stream.text(
        *messages.HANDSHAKE,
        messages.text({"type": "FEED_CONFIG", "channel": 1, "detail": PLANTED_DEVICE_TOKEN}),
        messages.text({"type": "SOMETHING_NEW", "channel": 0, "detail": PLANTED_PASSWORD}),
        messages.feed_data(
            messages.quote("TSLA", note=PLANTED_ACCOUNT_NUMBER),
            messages.quote("AAPL", bidPrice=1, note=PLANTED_DEVICE_TOKEN),
        ),
        messages.feed_data(messages.quote("AAPL", bidPrice=PLANTED_ACCOUNT_NUMBER)),
    )

    with leak_check(*ALL_PLANTED) as check:
        subscriber.subscribe()
        (update,) = subscriber.take(1)
        with pytest.raises(UnreadableFieldError) as excinfo:
            subscriber.next_update()
        check.inspect(excinfo.value)

    assert update.raw["note"] == PLANTED_DEVICE_TOKEN
    assert_credentials_travelled(subscriber)
    assert all(record.levelno <= logging.INFO for record in check.records)


def test_the_open_subscriptions_repr_holds_neither_token(subscriber: Subscriber):
    plant_session(subscriber)
    subscriber.stream.text(*messages.HANDSHAKE)
    subscriber.subscribe()
    quotes = subscriber.sync_quotes() if subscriber.kind == "Client" else subscriber.async_quotes()

    shown = repr(quotes._feed.subscription)

    assert PLANTED_ACCESS_TOKEN not in shown
    assert PLANTED_STREAM_TOKEN not in shown
    assert_credentials_travelled(subscriber)


def test_a_refused_opening_carrying_planted_values_leaks_nothing(subscriber: Subscriber):
    plant_session(subscriber)
    subscriber.stream.refuse(
        403, json={"detail": PLANTED_ACCOUNT_NUMBER, "token": PLANTED_ACCESS_TOKEN}
    )

    with leak_check(*ALL_PLANTED) as check:
        with pytest.raises(RequestRefusedError) as excinfo:
            subscriber.subscribe()
        check.inspect(excinfo.value)

    assert subscriber.stream.subprotocols == [("bearer", PLANTED_ACCESS_TOKEN)]


# Every end and the timeout, credentials planted in a close reason and an ERROR


def close_reason_ending(subscriber: Subscriber) -> None:
    subscriber.stream.close(1011, f"bye {PLANTED_ACCESS_TOKEN} {PLANTED_STREAM_TOKEN}")


def error_ending(subscriber: Subscriber) -> None:
    subscriber.stream.text(
        messages.error("UNAUTHORIZED", f"token {PLANTED_STREAM_TOKEN} for {PLANTED_ACCOUNT_NUMBER}")
    )


def other_endings(message: str) -> Callable[[Subscriber], None]:
    def script(subscriber: Subscriber) -> None:
        subscriber.stream.text(message)

    return script


def lost_ending(subscriber: Subscriber) -> None:
    subscriber.stream.fail()


def silent_ending(subscriber: Subscriber) -> None:
    """Nothing more: the silent-stream bound passes on the fake clock."""


ENDINGS = [
    pytest.param(close_reason_ending, QuoteStreamEndedError, id="close-reason"),
    pytest.param(error_ending, QuoteStreamEndedError, id="error-message"),
    pytest.param(
        other_endings(messages.CHANNEL_CLOSED), QuoteStreamEndedError, id="channel-closed"
    ),
    pytest.param(other_endings(messages.UNAUTHORIZED), QuoteStreamEndedError, id="session"),
    pytest.param(other_endings(f"{{{PLANTED_PASSWORD}"), QuoteStreamEndedError, id="unreadable"),
    pytest.param(lost_ending, QuoteStreamEndedError, id="lost"),
    pytest.param(silent_ending, QuoteStreamTimeoutError, id="silent"),
]


@pytest.mark.parametrize(("ending", "error"), ENDINGS)
def test_every_end_and_the_timeout_leak_nothing(
    subscriber: Subscriber, ending: Callable[[Subscriber], None], error: type[Exception]
):
    plant_session(subscriber)
    subscriber.stream.text(*messages.HANDSHAKE)

    with leak_check(*ALL_PLANTED) as check:
        subscriber.subscribe()
        ending(subscriber)
        with pytest.raises(error) as excinfo:
            subscriber.next_update()
        check.inspect(excinfo.value)

    assert_credentials_travelled(subscriber)
    assert all(record.levelno <= logging.INFO for record in check.records)


def test_the_close_reason_keeps_robinhoods_text_with_the_credentials_masked(
    subscriber: Subscriber,
):
    plant_session(subscriber)
    subscriber.stream.text(*messages.HANDSHAKE)
    subscriber.subscribe()
    close_reason_ending(subscriber)

    with pytest.raises(QuoteStreamEndedError) as excinfo:
        subscriber.next_update()

    assert excinfo.value.reason == "bye ***REDACTED*** ***REDACTED***"


def test_masking_replaces_each_secret_and_skips_an_empty_one():
    text = f"a {PLANTED_ACCESS_TOKEN} b {PLANTED_STREAM_TOKEN}"

    assert protocol.masked(text, ("", PLANTED_ACCESS_TOKEN, PLANTED_STREAM_TOKEN)) == (
        "a ***REDACTED*** b ***REDACTED***"
    )
