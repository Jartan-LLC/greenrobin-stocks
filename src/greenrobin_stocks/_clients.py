"""``Client`` and ``AsyncClient``: the core bases joined with every slot.

The constructors build the client's state, then call each slot's construction hook. The
docstrings below are completed at import from the slots' fragments, so a slot documents
its own settings and rules from its own files.
"""

import httpx2

from greenrobin_stocks import _request
from greenrobin_stocks._core import (
    OMITTED,
    AsyncCore,
    SyncCore,
    new_async_state,
    new_sync_state,
)


class Client(SyncCore):
    """A Robinhood client whose methods block until their requests complete.

    Each client holds its own session headers, login state and settings, so several clients
    in one program never share them. A ``Client`` may be used from several threads at once.

    Call ``close()`` when done, or use the client in a ``with`` block, to close the httpx2
    client it built; an ``http_client`` you passed is left open for you to close.

    {client_doc}
    """

    def __init__(
        self, *, http_client: httpx2.Client | None = None, timeout: float = OMITTED
    ) -> None:
        """Build a client, not logged in.

        A ``Client`` may be used from several threads at once. Call ``close()`` when done;
        an ``http_client`` you passed is left open.

        Args:
            http_client: An ``httpx2.Client`` you built, for proxies, event hooks or a
                custom transport, used as given and never reconfigured. By default the
                client builds its own ``httpx2.Client``, which follows redirects.
            timeout: The client's request timeout, in seconds.{timeout_doc}
        """
        self._state = new_sync_state(http_client)
        try:
            _request.construct(self._state, timeout)
        except BaseException:
            self.close()
            raise


class AsyncClient(AsyncCore):
    """A Robinhood client whose methods are coroutines, which never block the event loop.

    Each client holds its own session headers, login state and settings, so several clients
    in one program never share them. An ``AsyncClient`` is used from one event loop; for
    several threads, use a ``Client``.

    Await ``close()`` when done, or use the client in an ``async with`` block, to close the
    httpx2 client it built; an ``http_client`` you passed is left open for you to close.

    {client_doc}
    """

    def __init__(
        self, *, http_client: httpx2.AsyncClient | None = None, timeout: float = OMITTED
    ) -> None:
        """Build a client, not logged in.

        An ``AsyncClient`` is used from one event loop. Await ``close()`` when done; an
        ``http_client`` you passed is left open.

        Args:
            http_client: An ``httpx2.AsyncClient`` you built, for proxies, event hooks or a
                custom transport, used as given and never reconfigured. By default the
                client builds its own ``httpx2.AsyncClient``, which follows redirects.
            timeout: The client's request timeout, in seconds.{timeout_doc}
        """
        # An own httpx2.AsyncClient has opened no connection yet, so a failing hook leaves
        # nothing to close (and close() is a coroutine this constructor can't await).
        self._state = new_async_state(http_client)
        _request.construct(self._state, timeout)


def _complete(owner: object, **fragments: str) -> None:
    if owner.__doc__ is not None:
        owner.__doc__ = owner.__doc__.format(**fragments)


for _cls in (Client, AsyncClient):
    _complete(_cls, client_doc=_request.CLIENT_DOC)
    _complete(_cls.__init__, timeout_doc=_request.TIMEOUT_DOC)
