"""The owner of a quote stream's connection, the one code in ``_streaming`` that closes it.

``stream_quotes`` makes the owner before the opening. The owner holds the connection from
the step that receives it from the upgrade, recording it among the client's open stream
connections, and runs every routine that touches it, the opening and then each stream
step, through the client's driver. When one of them fails, with an ``Exception``, an
interrupt or a cancellation, between effects or during one, the owner closes the held
connection and raises the same exception. It sits around the driver call because only
there are both kinds of failure seen: a routine that an interrupt closes can't yield its
own close, and the errors a routine raises itself (a refused message, an unreadable field,
the handshake's timeout) never reach the connection.
"""

from typing import TypeVar

from httpx2.websockets import WebSocketNetworkError

# httpx2 raises wsproto's error unwrapped for a send on a connection that has ended.
from wsproto.utilities import LocalProtocolError

from greenrobin_stocks._core import (
    ClientState,
    Connection,
    Routine,
    close_stream_async,
    close_stream_sync,
    run_async,
    run_sync,
    send_message,
)

_T = TypeVar("_T")

NOT_HELD = (
    "the stream's opening holds no connection yet; this is a bug in greenrobin-stocks: report it "
    "at https://github.com/Jartan-LLC/greenrobin-stocks/issues"
)


def try_send(connection: Connection, message: str) -> Routine[bool]:
    """Send ``message``; ``False`` if the connection had already ended, so it can't be sent.

    A send after Robinhood closed the connection, or after it was lost, fails; the next
    wait then raises how it ended, so the failed send itself is not the end reported.
    """
    try:
        yield from send_message(connection, message)
    except (WebSocketNetworkError, LocalProtocolError):
        return False
    return True


class StreamOwner:
    """Holds one stream's connection, runs its routines, and closes it on any failure.

    ``Client`` calls ``run``, ``close`` and ``stop`` from any thread; ``AsyncClient`` awaits
    ``arun`` and ``aclose`` and calls ``stop`` in any task on its loop.
    """

    def __init__(self, state: ClientState) -> None:
        """Own a stream of the client whose state is ``state``; nothing is held yet."""
        self._state = state
        self._held: Connection | None = None

    def hold(self, connection: Connection, attempt: object) -> None:
        """Hold ``connection``, opened by the upgrade ``attempt``, and record it on the client.

        Recording it as an open stream of the client ends ``attempt`` in the same step.
        """
        self._held = connection
        self._state.add_stream(connection, attempt)

    @property
    def connection(self) -> Connection:
        """The held connection.

        Raises:
            RuntimeError: Nothing is held yet.
        """
        if self._held is None:
            raise RuntimeError(NOT_HELD)
        return self._held

    @property
    def closed(self) -> bool:
        """Whether the held connection is stopped: by a stop, a close or a failure."""
        return self._held is not None and self._held.stopped

    def run(self, routine: Routine[_T]) -> _T:
        """Run ``routine`` on the blocking driver; on any failure close the held connection.

        Returns:
            The routine's result.
        """
        try:
            return run_sync(self._state, routine)
        except BaseException:
            if self._held is not None:
                close_stream_sync(self._state, self._held)
            raise

    async def arun(self, routine: Routine[_T]) -> _T:
        """Await ``routine`` on the awaiting driver; on any failure close the held connection.

        Returns:
            The routine's result.
        """
        try:
            return await run_async(self._state, routine)
        except BaseException:
            if self._held is not None:
                await close_stream_async(self._state, self._held)
            raise

    def stop(self) -> None:
        """End a pending wait on the held connection, and every later one, at once."""
        if self._held is not None:
            self._held.stop()

    def close(self) -> None:
        """Stop, then close the held connection; returns once it is released."""
        self.stop()
        if self._held is not None:
            close_stream_sync(self._state, self._held)

    async def aclose(self) -> None:
        """Stop, then close the held connection, as ``close`` does, awaited."""
        self.stop()
        if self._held is not None:
            await close_stream_async(self._state, self._held)
