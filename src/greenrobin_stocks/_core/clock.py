"""The clock a client reads "now" from and waits on; tests replace it with a fake."""

import asyncio
import time
from typing import Protocol


class Clock(Protocol):
    """Wall-clock time and the two waits, blocking and awaitable."""

    def now(self) -> float:
        """Return the current time, in seconds since the epoch."""
        ...

    def sleep(self, seconds: float) -> None:
        """Block for ``seconds``."""
        ...

    async def asleep(self, seconds: float) -> None:
        """Wait ``seconds`` without blocking the event loop."""
        ...


class SystemClock:
    """The real clock. A negative wait is no wait, on both drivers alike."""

    def now(self) -> float:
        """Return ``time.time()``."""
        return time.time()

    def sleep(self, seconds: float) -> None:
        """Block for ``seconds``, or not at all if it is negative."""
        time.sleep(max(seconds, 0.0))

    async def asleep(self, seconds: float) -> None:
        """Await ``seconds``, or not at all if it is negative."""
        await asyncio.sleep(max(seconds, 0.0))
