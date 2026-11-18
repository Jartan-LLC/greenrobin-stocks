"""The leak check over the subscription, on both clients ("leak-story", SD-6 and SD-9).

The planted access token rides in the client's ``Authorization`` (so in the upgrade's
subprotocols), the planted stream token in the token read's answer (so in ``AUTH``), and
the rest of the planted set inside the stream's messages. Every record of every logger at
every level, and every exception the cases raise, goes through ``leak_check``. Each case
also shows the planted values did travel, so the check had something to find.
"""

import logging

import pytest

from greenrobin_stocks import RequestRefusedError, UnreadableFieldError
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
