"""Read cases and never-call entries of the streaming slot (CAP-019, #85).

The one case subscribes to ``LIVE_SYMBOL``, a public stock symbol, in a ``with`` block,
collects every update for ``LIVE_WAIT_SECONDS`` (longer than the stream's 150-second
silent bound, so a dead stream fails the case) and returns them: the summariser reports
their count and field names. A timer closes the stream from another thread when the wait
is over, which ends the iteration with no exception. Zero updates pass, since the market
may be closed; an exception fails the case with its type only.

The opening sends GETs only: the quotes read, the token read and the WebSocket upgrade.
Importing this module reads nothing, logs in to nothing and reaches no network.
"""

import threading
from collections.abc import Callable
from typing import Protocol

from tests.integration.registry import CaseContext, NeverCall, ReadCase

LIVE_SYMBOL = "SPY"
LIVE_WAIT_SECONDS = 160


class _Timer(Protocol):
    def start(self) -> None: ...
    def cancel(self) -> None: ...


# Builds the timer that closes the stream; the in-process test replaces it.
timer_factory: Callable[[float, Callable[[], None]], _Timer] = threading.Timer


def _stream_quotes(ctx: CaseContext) -> object:
    updates: list[object] = []
    with ctx.client.stream_quotes(LIVE_SYMBOL) as stream:
        timer = timer_factory(LIVE_WAIT_SECONDS, stream.close)
        timer.start()
        try:
            updates.extend(stream)
        finally:
            timer.cancel()
    return updates


CASES: tuple[ReadCase, ...] = (ReadCase("stream_quotes", _stream_quotes),)
NEVER_CALL: tuple[NeverCall, ...] = ()
