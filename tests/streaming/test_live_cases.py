"""In-process checks of the streaming case module, against an autospec ``Client``.

The case's call runs against a ``create_autospec`` stand-in for ``Client``, which records
the call and checks its arguments against the real signature, and once on a harness
``Client`` on the suite mock and the scripted stream. The timer is injected, so no case
waits on the wall clock. The assertions name this module's case only.
"""

import json
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar, Protocol, cast
from unittest.mock import call, create_autospec

import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    FullLoginRequiredError,
    QuoteStream,
    QuoteStreamEndedError,
    QuoteStreamTimeoutError,
    UnknownQuoteSymbolsError,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._streaming import protocol
from greenrobin_stocks._streaming.models import StockQuoteUpdate
from tests.conftest import HttpMock
from tests.integration import registry
from tests.integration.cases import streaming
from tests.integration.registry import CaseContext
from tests.streaming import messages
from tests.streaming.conftest import LIMIT, HeldClock, Subscriber, new_subscriber

pytestmark = pytest.mark.unit

UPDATES = [
    build(StockQuoteUpdate, {"symbol": "SPY", "bid_price": "1.25"}),
    build(StockQuoteUpdate, {"symbol": "SPY", "ask_price": "1.30"}),
]
SHARE_CLASS_UPDATES = [
    build(StockQuoteUpdate, {"symbol": "BRK.B", "bid_price": "500.10"}),
    build(StockQuoteUpdate, {"symbol": "BRK.B", "ask_price": "500.20"}),
]


class FakeStream:
    """A stream that gives its updates, then waits until closed, as a quiet live one does."""

    def __init__(self, updates: list[StockQuoteUpdate]) -> None:
        self._updates = list(updates)
        self.closes = 0
        self.read = 0

    def __enter__(self) -> "FakeStream":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __iter__(self) -> Iterator[StockQuoteUpdate]:
        while self._updates:
            self.read += 1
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


class Subscriptions:
    """Stands in for ``Client.stream_quotes``: one ``FakeStream`` per subscription.

    Each symbol's answer is its updates, or the exception a subscription asking for it
    raises, as an unknown symbol's ``UnknownQuoteSymbolsError`` does before any stream opens.
    """

    def __init__(self, answers: dict[str, list[StockQuoteUpdate] | Exception]) -> None:
        self._answers = answers
        self.streams: list[FakeStream] = []

    def __call__(self, input_symbols: str | list[str]) -> FakeStream:
        symbols = [input_symbols] if isinstance(input_symbols, str) else input_symbols
        updates: list[StockQuoteUpdate] = []
        for symbol in symbols:
            answer = self._answers[symbol]
            if isinstance(answer, Exception):
                raise answer
            updates.extend(answer)
        stream = FakeStream(updates)
        self.streams.append(stream)
        return stream


def stand_in_for(
    answers: dict[str, list[StockQuoteUpdate] | Exception],
) -> tuple[Any, Subscriptions]:
    stand_in = create_autospec(Client, instance=True)
    subscriptions = Subscriptions(answers)
    stand_in.stream_quotes.side_effect = subscriptions
    return stand_in, subscriptions


def test_the_case_reads_spy_then_brk_b_each_on_its_own_subscription_closed_on_its_timer(
    immediate_timer: list[ImmediateTimer], tmp_path: Path
):
    # GIVEN both symbols give updates
    stand_in, subscriptions = stand_in_for({"SPY": UPDATES, "BRK.B": SHARE_CLASS_UPDATES})

    # WHEN the case runs
    value = own_case().call(CaseContext(stand_in, None, tmp_path))

    # THEN SPY's subscription, then BRK.B's on its own
    assert stand_in.stream_quotes.call_args_list == [call("SPY"), call("BRK.B")]
    spy, brk_b = subscriptions.streams
    # AND SPY's read ran on a 160 s timer and BRK.B's on a 90 s one, each closing its own
    # stream and cancelled once the read ended
    assert [(t.seconds, t.function) for t in immediate_timer] == [
        (160, spy.close),
        (90, brk_b.close),
    ]
    assert all(t.cancelled for t in immediate_timer)
    assert all(stream.closes >= 1 for stream in subscriptions.streams)
    # AND SPY's read took every update, BRK.B's ended at its first
    assert (spy.read, brk_b.read) == (len(UPDATES), 1)
    # AND the value is SPY's updates, with BRK.B's outcome as a line holding no value
    assert value == registry.Noted(UPDATES, ("stream_quotes: share class: updates arrived",))


@pytest.mark.parametrize(
    ("answer", "line"),
    [
        (UnknownQuoteSymbolsError(["BRK.B"]), "unknown to the quotes lookup"),
        ([], "no update in 90 s"),
        (QuoteStreamTimeoutError(150), "ended: QuoteStreamTimeoutError"),
        (
            QuoteStreamEndedError("robinhood", code=1001),
            "ended: QuoteStreamEndedError robinhood 1001",
        ),
        (
            ConnectionFailedError(method="GET", url="https://api.robinhood.com/x/"),
            "raised ConnectionFailedError",
        ),
    ],
    ids=["unknown to the lookup", "silent", "timed out", "ended", "other failure"],
)
def test_spy_passes_the_case_whatever_brk_b_s_read_gives(
    immediate_timer: list[ImmediateTimer],
    tmp_path: Path,
    answer: list[StockQuoteUpdate] | Exception,
    line: str,
):
    # GIVEN SPY gives updates, and BRK.B's subscription gives the case's answer
    stand_in, _ = stand_in_for({"SPY": UPDATES, "BRK.B": answer})

    # WHEN the case runs
    value = own_case().call(CaseContext(stand_in, None, tmp_path))

    # THEN it passes on SPY's updates, BRK.B read on its own, and the line says how it went
    assert stand_in.stream_quotes.call_args_list == [call("SPY"), call("BRK.B")]
    assert value == registry.Noted(UPDATES, (f"stream_quotes: share class: {line}",))


def test_a_lost_session_during_brk_b_s_read_propagates_from_the_case(
    immediate_timer: list[ImmediateTimer], tmp_path: Path
):
    # GIVEN SPY gives updates, and BRK.B's subscription finds the session can't be renewed
    stand_in, _ = stand_in_for({"SPY": UPDATES, "BRK.B": FullLoginRequiredError()})

    # THEN the case raises it, for the runner to stop the run, instead of noting a line
    with pytest.raises(FullLoginRequiredError):
        own_case().call(CaseContext(stand_in, None, tmp_path))
    assert stand_in.stream_quotes.call_args_list == [call("SPY"), call("BRK.B")]


def test_the_case_fails_when_no_spy_update_arrives_in_the_wait_and_reads_no_brk_b(
    immediate_timer: list[ImmediateTimer], tmp_path: Path
):
    stand_in, subscriptions = stand_in_for({"SPY": [], "BRK.B": SHARE_CLASS_UPDATES})

    with pytest.raises(streaming.NoQuoteUpdateError):
        own_case().call(CaseContext(stand_in, None, tmp_path))

    stand_in.stream_quotes.assert_called_once_with("SPY")
    assert subscriptions.streams[0].closes >= 1


def test_the_wait_outlasts_the_silent_stream_bound():
    assert (streaming.LIVE_SYMBOL, streaming.SHARE_CLASS_SYMBOL) == ("SPY", "BRK.B")
    assert streaming.LIVE_WAIT_SECONDS > protocol.SILENT_SECONDS


def test_both_reads_end_well_within_pytests_thread_dump_timeout(pytestconfig: pytest.Config):
    # A live run past the timeout prints every thread's traceback, which reads as a failure.
    # The rest of it is left for the two subscriptions' openings.
    timeout = float(pytestconfig.getini("faulthandler_timeout"))
    waits = streaming.LIVE_WAIT_SECONDS + streaming.SHARE_CLASS_WAIT_SECONDS

    assert timeout - waits >= 30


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

    # The timer closes the stream before any update is read, so the case raises before it
    # subscribes to BRK.B.
    with pytest.raises(streaming.NoQuoteUpdateError):
        own_case().call(CaseContext(client, None, tmp_path))

    methods = [c.request.method for c in sync_subscriber.http.calls]
    methods += [opening.method for opening in sync_subscriber.stream.openings]
    assert methods == ["GET", "GET", "GET"]
    assert sync_subscriber.stream.client_close == (1000, "")
    sent = [json.loads(message) for message in sync_subscriber.stream.sent]
    assert [m["add"] for m in sent if m["type"] == "FEED_SUBSCRIPTION"] == [
        [{"type": "Quote", "symbol": "SPY"}]
    ]


# The quiet-stream probe

CLOSE_CODE = 1001


class Resubscriber:
    """Stands in for the probe's ``Client``: each subscription opens on a new harness client.

    Each client has its own scripted stream and a ``HeldClock``, so a read after a pause
    ends only by a message, an end or a stop. A pause moves that clock by its length, as a
    real one passes, and the server meanwhile sends what ``during`` gives for it: a close
    frame, one update, or nothing. The subscription at index ``opening_ends``, if any, gets
    a close frame in place of the handshake, so its opening raises.
    """

    def __init__(
        self, http: HttpMock, during: Callable[[int], str], opening_ends: int | None = None
    ) -> None:
        self._http = http
        self._during = during
        self._opening_ends = opening_ends
        self.runs: list[Subscriber] = []
        self.sent_before_pause: list[str] = []

    def stream_quotes(self, input_symbols: str) -> QuoteStream:
        run = new_subscriber("Client", self._http)
        ends = len(self.runs) == self._opening_ends
        self.runs.append(run)
        if ends:
            symbols = (input_symbols,)
            run.http.get(messages.QUOTES_URL, json=messages.quotes_answer(symbols))
            run.http.get(messages.TOKEN_URL, json=messages.token_answer())
            run.stream.close(CLOSE_CODE)
        else:
            run.prepare((input_symbols,))
        run.subscribe(input_symbols)
        run.hold()
        return run.sync_quotes()

    def pause(self, seconds: float) -> None:
        run = self.runs[-1]
        self.sent_before_pause.append(json.loads(run.stream.sent[-1])["type"])
        run.clock._advance(seconds)
        match self._during(int(seconds)):
            case "close":
                run.stream.close(CLOSE_CODE)
            case "update":
                run.stream.text(messages.feed_data(messages.quote("SPY", bidPrice=1.25)))
            case _:
                pass

    def timer(self, seconds: float, function: Callable[[], None]) -> "StopWhenWaiting":
        clock = self.runs[-1].clock
        assert isinstance(clock, HeldClock)
        return StopWhenWaiting(seconds, function, clock)

    def finish(self) -> None:
        for run in self.runs:
            run.finish()


class StopWhenWaiting:
    """A timer that runs its function once the read waits for more, as a quiet stream does."""

    def __init__(self, seconds: float, function: Callable[[], None], clock: HeldClock) -> None:
        self.seconds = seconds
        self._function = function
        self._clock = clock
        self._cancelled = threading.Event()
        self._thread = threading.Thread(target=self._run)

    def _run(self) -> None:
        while not self._cancelled.is_set():
            if self._clock.entered.wait(0.01):
                self._function()
                return

    def start(self) -> None:
        self._thread.start()

    def cancel(self) -> None:
        self._cancelled.set()
        self._thread.join(LIMIT)
        assert not self._thread.is_alive(), "the timer's close didn't return"


@dataclass(frozen=True)
class ProbeResult:
    """What one probe run returned, and the stand-in it ran on."""

    results: list[streaming.PauseResult]
    resubscriber: Resubscriber


class ProbeRun(Protocol):
    """Runs the probe on a new stand-in; ``during`` says what the server does per pause."""

    def __call__(
        self,
        during: Callable[[int], str],
        opening_seconds: float = 0.0,
        opening_ends: int | None = None,
    ) -> ProbeResult: ...


@pytest.fixture
def probe(http: HttpMock, monkeypatch: pytest.MonkeyPatch) -> Iterator[ProbeRun]:
    """Run the probe on a ``Resubscriber`` whose server does what the case says per pause."""
    runs: list[Resubscriber] = []
    now = [0.0]

    def run(
        during: Callable[[int], str],
        opening_seconds: float = 0.0,
        opening_ends: int | None = None,
    ) -> ProbeResult:
        resubscriber = Resubscriber(http, during, opening_ends)
        runs.append(resubscriber)

        def subscribe(input_symbols: str) -> QuoteStream:
            now[0] += opening_seconds
            return resubscriber.stream_quotes(input_symbols)

        def pause(seconds: float) -> None:
            now[0] += seconds + streaming.PROBE_READ_SECONDS
            resubscriber.pause(seconds)

        monkeypatch.setattr(streaming, "timer_factory", resubscriber.timer)
        monkeypatch.setattr(streaming, "pause", pause)
        monkeypatch.setattr(streaming, "elapsed", lambda: now[0])
        client = cast("Client", SimpleNamespace(stream_quotes=subscribe))
        return ProbeResult(streaming.probe_quiet_stream(client), resubscriber)

    try:
        yield run
    finally:
        for resubscriber in runs:
            resubscriber.finish()


def test_the_probe_pauses_on_a_new_subscription_each_time_and_reports_each_end(probe: ProbeRun):
    # GIVEN a server that closes the stream in the 105 s and 165 s pauses and later ones,
    # and sends an update in every other
    ended = {105, 165, 195}

    # WHEN the probe runs
    run = probe(lambda seconds: "close" if seconds in ended else "update")

    # THEN every pause ran on its own subscription, straight after the subscription was sent
    assert [r.seconds for r in run.results] == list(streaming.PROBE_PAUSES)
    assert len(run.resubscriber.runs) == len(streaming.PROBE_PAUSES)
    assert set(run.resubscriber.sent_before_pause) == {"FEED_SUBSCRIPTION"}
    # AND a pause after an end ran on a new subscription and survived
    end = f"QuoteStreamEndedError robinhood {CLOSE_CODE}"
    assert [r.end for r in run.results] == [None, None, end, None, end, end]
    assert streaming.probe_lines(run.results) == [
        "quiet stream: 45 s survived",
        "quiet stream: 75 s survived",
        f"quiet stream: 105 s ended: {end}",
        "quiet stream: 135 s survived",
        f"quiet stream: 165 s ended: {end}",
        f"quiet stream: 195 s ended: {end}",
        f"quiet stream: longest survived 135 s; first ended 105 s: {end}",
    ]
    # AND each stream's read was stopped by the timer or ended by the server, then closed
    assert all(r.stream.client_close is not None for r in run.resubscriber.runs)


def test_a_pause_past_the_silent_bound_with_nothing_sent_reads_as_a_timeout(probe: ProbeRun):
    # GIVEN a server that sends nothing at all after the opening
    run = probe(lambda seconds: "nothing")

    # THEN pauses shorter than the silent-stream bound survive, longer ones time out
    silent = protocol.SILENT_SECONDS
    assert [(r.seconds, r.end) for r in run.results] == [
        (s, None if s < silent else "QuoteStreamTimeoutError") for s in streaming.PROBE_PAUSES
    ]
    assert streaming.probe_lines(run.results)[-1] == (
        "quiet stream: longest survived 135 s; first ended 165 s: QuoteStreamTimeoutError"
    )


def test_the_probe_starts_no_pause_that_would_end_past_its_bound(probe: ProbeRun):
    # GIVEN openings slow enough that the last pause would end past the bound
    run = probe(lambda seconds: "update", opening_seconds=30)

    # THEN the probe stops before that pause, and reports the pauses it ran
    assert [r.seconds for r in run.results] == list(streaming.PROBE_PAUSES[:-1])
    assert len(run.resubscriber.runs) == len(streaming.PROBE_PAUSES) - 1
    assert streaming.probe_lines(run.results)[-1] == (
        "quiet stream: longest survived 165 s; first ended none"
    )


def test_a_stream_ended_during_an_opening_is_that_pauses_end_and_the_probes_last(
    probe: ProbeRun,
):
    # GIVEN a server that ends the third subscription during its opening
    run = probe(lambda seconds: "update", opening_ends=2)

    # THEN the pauses before it are reported, then its end, and no later pause ran
    end = f"QuoteStreamEndedError robinhood {CLOSE_CODE} at the opening"
    assert [(r.seconds, r.end) for r in run.results] == [(45, None), (75, None), (105, end)]
    assert len(run.resubscriber.runs) == 3
    assert streaming.probe_lines(run.results)[-1] == (
        f"quiet stream: longest survived 75 s; first ended 105 s: {end}"
    )


def test_the_probe_lines_say_none_when_no_pause_survived():
    results = [streaming.PauseResult(45, "QuoteStreamEndedError lost")]

    assert streaming.probe_lines(results) == [
        "quiet stream: 45 s ended: QuoteStreamEndedError lost",
        "quiet stream: longest survived none; first ended 45 s: QuoteStreamEndedError lost",
    ]


def test_the_pauses_straddle_the_keepalive_timeout_and_the_silent_bound_within_the_bound():
    pauses = streaming.PROBE_PAUSES

    assert list(pauses) == sorted(set(pauses))
    assert pauses[0] < protocol.KEEPALIVE_TIMEOUT < pauses[1]
    assert pauses[-1] > protocol.SILENT_SECONDS
    reads = len(pauses) * streaming.PROBE_READ_SECONDS
    assert sum(pauses) + reads <= streaming.PROBE_BOUND_SECONDS
