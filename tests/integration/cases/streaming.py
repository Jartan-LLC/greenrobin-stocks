"""Read cases and never-call entries of the streaming area (#85).

The one case subscribes to ``LIVE_SYMBOL``, a public stock symbol, in a ``with`` block,
collects every update for ``LIVE_WAIT_SECONDS`` (longer than the stream's silent-stream
bound, so a dead stream fails the case) and returns them: the summariser reports their
count and field names. A timer closes the stream from another thread when the wait is
over, which ends the iteration with no exception. No update in the wait raises
``NoQuoteUpdateError``, so a stream that keeps itself alive but gives no update fails; an
exception fails the case with its type only.

After that read passes, the case subscribes to ``SHARE_CLASS_SYMBOL``, a share-class
symbol, on its own and reads it until its first update, for at most
``SHARE_CLASS_WAIT_SECONDS``. That read never fails the case: it notes one line, in report
terms, saying whether updates arrived, none did, the quotes lookup doesn't know the symbol,
or the read ended or raised, by the exception's class. A ``FullLoginRequiredError`` isn't
noted: it propagates, and the run stops on it. Its wait is shorter than the silent-stream
bound, so a stream that went silent reads as ``no update`` rather than a timeout: the SPY
read before it has already shown that the stream stays alive past that bound.

The quiet-stream probe, ``probe_quiet_stream``, which ``test_live.py::test_quiet_stream``
runs and the drift check doesn't, measures how long Robinhood keeps a stream open while
the client sends nothing. For each pause of ``PROBE_PAUSES``, shortest first, it subscribes
anew, so the client's silence starts with the subscription it just sent, reads nothing
for the pause, then reads for ``PROBE_READ_SECONDS``. The stream survived the pause when
that read ends with no exception; otherwise the exception tells how it ended. It starts no
pause that would end past ``PROBE_BOUND_SECONDS`` from its start. ``probe_lines`` gives
each pause's line and the closing line, in report terms: the pause in seconds, and for an
end the exception's class, ``how`` and close code, never Robinhood's reason.

The opening sends GETs only: the quotes read, the token read and the WebSocket upgrade.
Importing this module reads nothing, logs in to nothing and reaches no network.
"""

import itertools
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Protocol

from greenrobin_stocks import (
    Client,
    FullLoginRequiredError,
    QuoteStream,
    QuoteStreamEndedError,
    QuoteStreamError,
    StockQuoteUpdate,
    UnknownQuoteSymbolsError,
)
from tests.integration.registry import CaseContext, NeverCall, Noted, ReadCase

LIVE_SYMBOL = "SPY"
# Subscribed as the stream spells it, BRK/B; its updates read BRK.B.
SHARE_CLASS_SYMBOL = "BRK.B"
LIVE_WAIT_SECONDS = 160
# Both waits fit in pytest's ``faulthandler_timeout`` with time left for the two openings:
# a test past it prints every thread's traceback, which reads as a failure.
SHARE_CLASS_WAIT_SECONDS = 90


class _Timer(Protocol):
    def start(self) -> None: ...
    def cancel(self) -> None: ...


class NoQuoteUpdateError(Exception):
    """The stream gave no update for ``LIVE_SYMBOL`` in ``LIVE_WAIT_SECONDS``."""


# Builds the timer that closes the stream; the in-process test replaces it.
timer_factory: Callable[[float, Callable[[], None]], _Timer] = threading.Timer

# The probe's pauses, from below the keepalive timeout the client's SETUP asks for
# (``_streaming.protocol.KEEPALIVE_TIMEOUT``) to past the silent-stream bound
# (``_streaming.protocol.SILENT_SECONDS``).
PROBE_PAUSES: Final = (45, 75, 105, 135, 165, 195)
PROBE_READ_SECONDS: Final = 15
PROBE_BOUND_SECONDS: Final = 15 * 60

# The probe's pause and its clock for the bound; the in-process tests replace both.
pause: Callable[[float], None] = time.sleep
elapsed: Callable[[], float] = time.monotonic


def _read(
    client: Client, symbol: str, seconds: float, most: int | None = None
) -> list[StockQuoteUpdate]:
    """Read ``symbol``'s updates for ``seconds``, or until ``most`` of them arrived."""
    with client.stream_quotes(symbol) as stream:
        timer = timer_factory(seconds, stream.close)
        timer.start()
        try:
            return list(itertools.islice(stream, most))
        finally:
            timer.cancel()


def _share_class_read(client: Client) -> str:
    try:
        updates = _read(client, SHARE_CLASS_SYMBOL, SHARE_CLASS_WAIT_SECONDS, most=1)
    except UnknownQuoteSymbolsError:
        return "unknown to the quotes lookup"
    except QuoteStreamError as exc:
        return f"ended: {_end(exc)}"
    except FullLoginRequiredError:
        raise
    # Any other failure is reported too: this read measures, and never fails the case.
    except Exception as exc:
        return f"raised {type(exc).__name__}"
    return "updates arrived" if updates else f"no update in {SHARE_CLASS_WAIT_SECONDS} s"


def _stream_quotes(ctx: CaseContext) -> Noted:
    updates = _read(ctx.client, LIVE_SYMBOL, LIVE_WAIT_SECONDS)
    if not updates:
        raise NoQuoteUpdateError
    return Noted(updates, (f"stream_quotes: share class: {_share_class_read(ctx.client)}",))


CASES: tuple[ReadCase, ...] = (ReadCase("stream_quotes", _stream_quotes),)
NEVER_CALL: tuple[NeverCall, ...] = ()


@dataclass(frozen=True)
class PauseResult:
    """How a stream fared after one pause of the probe.

    Attributes:
        seconds: The pause, in which the client neither sent nor read.
        end: ``None`` when the stream survived it; else the exception's class name, with
            ``how`` and the close code when it carries them, then ``at the opening`` when
            the subscription's opening raised it, so the pause never ran.
    """

    seconds: int
    end: str | None


def _end(exc: QuoteStreamError) -> str:
    if not isinstance(exc, QuoteStreamEndedError):
        return type(exc).__name__
    code = "" if exc.code is None else f" {exc.code}"
    return f"{type(exc).__name__} {exc.how}{code}"


def _read_after_pause(stream: QuoteStream) -> str | None:
    """Read for ``PROBE_READ_SECONDS``; ``None`` if the stream lasted, else how it ended."""
    timer = timer_factory(PROBE_READ_SECONDS, stream.close)
    timer.start()
    try:
        for _ in stream:
            pass
    except QuoteStreamError as exc:
        return _end(exc)
    finally:
        timer.cancel()
    return None


def probe_quiet_stream(client: Client) -> list[PauseResult]:
    """Pause on a new subscription for each of ``PROBE_PAUSES`` and see if the stream lasts.

    During a pause the client neither sends nor reads, so messages back up until httpx2's
    bounded queue is full and it stops reading the socket. An end after a long pause can
    come from that backlog or from the missing keepalive, and the probe can't tell which:
    draining the backlog would mean waiting on the stream, and the public stream sends its
    keepalive whenever it waits.

    Returns:
        One result per pause run, shortest first; a pause that would end past
        ``PROBE_BOUND_SECONDS`` from the start isn't run, nor any after it. A stream that
        ends during its subscription's opening gives the last result.

    Raises:
        Exception: What a subscription's opening, or a read, raised other than the stream
            ending or going silent.
    """
    started = elapsed()
    results: list[PauseResult] = []
    for seconds in PROBE_PAUSES:
        if elapsed() - started + seconds + PROBE_READ_SECONDS > PROBE_BOUND_SECONDS:
            break
        try:
            stream = client.stream_quotes(LIVE_SYMBOL)
        except QuoteStreamError as exc:
            results.append(PauseResult(seconds, f"{_end(exc)} at the opening"))
            break
        with stream:
            pause(seconds)
            results.append(PauseResult(seconds, _read_after_pause(stream)))
    return results


def probe_lines(results: list[PauseResult]) -> list[str]:
    """The probe's report: one line per pause run, then the closing line.

    Returns:
        ``quiet stream: <n> s survived`` or ``quiet stream: <n> s ended: <end>`` per pause,
        then ``quiet stream: longest survived <n> s; first ended <n> s: <end>``, ``none``
        standing for either when no pause gives one.
    """
    lines = [
        f"quiet stream: {r.seconds} s " + ("survived" if r.end is None else f"ended: {r.end}")
        for r in results
    ]
    survived = [r.seconds for r in results if r.end is None]
    ended = [r for r in results if r.end is not None]
    longest = f"{max(survived)} s" if survived else "none"
    first = f"{ended[0].seconds} s: {ended[0].end}" if ended else "none"
    lines.append(f"quiet stream: longest survived {longest}; first ended {first}")
    return lines
