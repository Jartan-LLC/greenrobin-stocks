"""A client garbage-collected with a stream still open warns, as an unclosed file does.

Each case drops the last reference to the client and forces a collection inside the
warnings check, so the finalizer runs there whatever the garbage collector's timing. A
collection first clears what earlier cases left, and a warning is matched by the client's
own ``repr``, so a client another case left can't make a case pass or fail.
"""

import asyncio
import gc
import re
import warnings
from dataclasses import dataclass

import httpx2
import pytest

from greenrobin_stocks import AsyncClient, AsyncQuoteStream, QuoteStream
from tests.conftest import HttpMock
from tests.harness import CLIENT_KINDS
from tests.streaming.conftest import Subscriber, new_subscriber

pytestmark = pytest.mark.unit


@dataclass
class Left:
    """What a case closes once the client is gone: its stream, httpx2 client and loop."""

    unclosed: str
    quotes: QuoteStream | AsyncQuoteStream | None
    http: httpx2.Client | httpx2.AsyncClient
    runner: asyncio.Runner

    def close(self) -> None:
        try:
            if isinstance(self.quotes, AsyncQuoteStream):
                self.runner.run(self.quotes.aclose())
            elif self.quotes is not None:
                self.quotes.close()
        finally:
            if isinstance(self.http, httpx2.AsyncClient):
                self.runner.run(self.http.aclose())
            else:
                self.http.close()
            self.runner.close()


def _subscriber(kind: str, *, subscribed: bool, closed: bool) -> Subscriber:
    subscriber = new_subscriber(kind, HttpMock())
    if subscribed:
        subscriber.prepare()
        subscriber.subscribe()
    if closed:
        client = subscriber.client
        if isinstance(client, AsyncClient):
            subscriber.run(client.close())
        else:
            client.close()
    return subscriber


def _drop(held: list[Subscriber]) -> None:
    """Drop the last reference to the held subscriber, and so to its client, and collect."""
    held.clear()
    gc.collect()


def _left(subscriber: Subscriber) -> Left:
    return Left(
        f"unclosed {subscriber.client!r}",
        subscriber.quotes,
        subscriber.state.http,
        subscriber.runner,
    )


@pytest.mark.parametrize("kind", CLIENT_KINDS)
def test_a_client_collected_with_a_stream_open_emits_a_resource_warning(kind: str):
    # GIVEN a client with a stream open, held only by its subscriber
    gc.collect()
    held = [_subscriber(kind, subscribed=True, closed=False)]
    left = _left(held[0])
    try:
        # WHEN its last reference goes and the collector runs
        with pytest.warns(ResourceWarning, match=f"^{re.escape(left.unclosed)}: ") as caught:
            _drop(held)

        # THEN it warned once, naming itself
        assert [str(w.message).startswith(left.unclosed) for w in caught].count(True) == 1
    finally:
        left.close()


@pytest.mark.parametrize("kind", CLIENT_KINDS)
@pytest.mark.parametrize(
    ("subscribed", "closed"),
    [(True, True), (False, False)],
    ids=["closed after a stream opened", "no stream opened"],
)
def test_a_client_closed_or_with_no_stream_open_emits_none(
    kind: str, subscribed: bool, closed: bool
):
    # GIVEN a client, held only by its subscriber, closed after its stream opened, or that
    # never opened one
    gc.collect()
    held = [_subscriber(kind, subscribed=subscribed, closed=closed)]
    left = _left(held[0])
    try:
        # WHEN its last reference goes and the collector runs
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            _drop(held)

        # THEN it emitted no warning
        assert [str(w.message) for w in caught if str(w.message).startswith(left.unclosed)] == []
    finally:
        left.close()
