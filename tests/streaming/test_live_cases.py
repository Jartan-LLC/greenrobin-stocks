"""In-process checks of the streaming case module, against an autospec ``Client``.

The case's call runs against a ``create_autospec`` stand-in for ``Client``, which records
the call and checks its arguments against the real signature, and once on a harness
``Client`` on the suite mock and the scripted stream. The timer is injected, so no case
waits on the wall clock. The assertions name this module's case only.
"""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import ClassVar
from unittest.mock import create_autospec

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._models.base import build
from greenrobin_stocks._streaming import protocol
from greenrobin_stocks._streaming.models import StockQuoteUpdate
from tests.integration import registry
from tests.integration.cases import streaming
from tests.integration.registry import CaseContext
from tests.streaming.conftest import Subscriber

pytestmark = pytest.mark.unit

UPDATES = [
    build(StockQuoteUpdate, {"symbol": "SPY", "bid_price": "1.25"}),
    build(StockQuoteUpdate, {"symbol": "SPY", "ask_price": "1.30"}),
]


class FakeStream:
    """A stream that gives its updates, then waits until closed, as a quiet live one does."""

    def __init__(self, updates: list[StockQuoteUpdate]) -> None:
        self._updates = list(updates)
        self.closes = 0

    def __enter__(self) -> "FakeStream":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __iter__(self) -> Iterator[StockQuoteUpdate]:
        while self._updates:
            yield self._updates.pop(0)
        assert self.closes, "the iteration would wait here until the timer closes the stream"

    def close(self) -> None:
        self.closes += 1


class ImmediateTimer:
    """A timer whose ``start`` records its wait; the case's stream closes when started."""

    made: ClassVar[list["ImmediateTimer"]] = []

    def __init__(self, seconds: float, function: Callable[[], None]) -> None:
        self.seconds = seconds
        self.function = function
        self.cancelled = False
        ImmediateTimer.made.append(self)

    def start(self) -> None:
        self.function()

    def cancel(self) -> None:
        self.cancelled = True


@pytest.fixture
def immediate_timer(monkeypatch: pytest.MonkeyPatch) -> list[ImmediateTimer]:
    ImmediateTimer.made = []
    monkeypatch.setattr(streaming, "timer_factory", ImmediateTimer)
    return ImmediateTimer.made


def own_case() -> registry.ReadCase:
    (case,) = [c for c in streaming.CASES if c.method == "stream_quotes"]
    return case


def test_the_case_subscribes_to_spy_and_closes_on_the_timer_after_the_wait(
    immediate_timer: list[ImmediateTimer], tmp_path: Path
):
    # GIVEN a stand-in whose stream gives two updates, then waits until closed
    stand_in = create_autospec(Client, instance=True)
    fake = FakeStream(UPDATES)
    stand_in.stream_quotes.return_value = fake

    # WHEN the case runs
    value = own_case().call(CaseContext(stand_in, None, tmp_path))

    # THEN one subscription to SPY, a timer of 160 s closing the stream, and the updates
    stand_in.stream_quotes.assert_called_once_with("SPY")
    (timer,) = immediate_timer
    assert (timer.seconds, timer.function) == (160, fake.close)
    assert timer.cancelled
    assert value == UPDATES
    assert fake.closes >= 1


def test_the_wait_outlasts_the_silent_stream_bound():
    assert streaming.LIVE_SYMBOL == "SPY"
    assert streaming.LIVE_WAIT_SECONDS > protocol.SILENT_SECONDS


def test_the_case_takes_no_source_and_skips_on_nothing():
    case = own_case()

    assert (case.source, case.skip_on) == (None, ())
    assert streaming.NEVER_CALL == ()


def test_the_registry_holds_the_case_and_leaves_stream_quotes_covered():
    collected = registry.collect()

    assert "stream_quotes" in {c.method for c in collected.cases}
    assert "stream_quotes" not in registry.uncovered(Client, collected)


def test_on_a_harness_client_the_case_sends_only_gets(
    sync_subscriber: Subscriber, immediate_timer: list[ImmediateTimer], tmp_path: Path
):
    sync_subscriber.prepare(("SPY",))
    client = sync_subscriber.client
    assert isinstance(client, Client)

    value = own_case().call(CaseContext(client, None, tmp_path))

    assert value == []
    methods = [c.request.method for c in sync_subscriber.http.calls]
    methods += [opening.method for opening in sync_subscriber.stream.openings]
    assert methods == ["GET", "GET", "GET"]
    assert sync_subscriber.stream.client_close == (1000, "")
    sent = [json.loads(message) for message in sync_subscriber.stream.sent]
    assert [m["add"] for m in sent if m["type"] == "FEED_SUBSCRIPTION"] == [
        [{"type": "Quote", "symbol": "SPY"}]
    ]
