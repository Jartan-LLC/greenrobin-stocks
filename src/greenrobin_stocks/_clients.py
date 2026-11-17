"""``Client`` and ``AsyncClient``: the core bases joined with every slot, in slot order.

Each client derives from every slot's mixin, then its core base. The constructors build the
client's state, then call each slot's construction hook. The docstrings below are completed
at import from the slots' fragments, so a slot documents its own settings and rules from its
own files. ``greenrobin_stocks._core.seam`` says how a slot contributes.
"""

import inspect
from collections.abc import Iterable

import httpx2

from greenrobin_stocks import (
    _accounts,
    _banking,
    _crypto,
    _crypto_trading_api,
    _documents,
    _futures,
    _ipo,
    _market_data,
    _models,
    _option_orders,
    _options,
    _request,
    _sessions,
    _stock_orders,
    _streaming,
)
from greenrobin_stocks._core import (
    OMITTED,
    AsyncCore,
    ClientState,
    SyncCore,
    check_members,
    new_async_state,
    new_sync_state,
)

# The slot order, which the bases, the hook calls and the docstring sections follow.
SLOTS = (
    _request,
    _models,
    _sessions,
    _market_data,
    _accounts,
    _banking,
    _options,
    _stock_orders,
    _option_orders,
    _crypto,
    _documents,
    _futures,
    _streaming,
    _crypto_trading_api,
    _ipo,
)


def _construct(state: ClientState, timeout: float) -> None:
    # Each hook is read from its slot module when it runs, so a test can observe every call.
    _request.construct(state, timeout)
    _models.construct(state)
    _sessions.construct(state)
    _market_data.construct(state)
    _accounts.construct(state)
    _banking.construct(state)
    _options.construct(state)
    _stock_orders.construct(state)
    _option_orders.construct(state)
    _crypto.construct(state)
    _documents.construct(state)
    _futures.construct(state)
    _streaming.construct(state)
    _crypto_trading_api.construct(state)
    _ipo.construct(state)


class Client(
    _request.SyncMethods,
    _models.SyncMethods,
    _sessions.SyncMethods,
    _market_data.SyncMethods,
    _accounts.SyncMethods,
    _banking.SyncMethods,
    _options.SyncMethods,
    _stock_orders.SyncMethods,
    _option_orders.SyncMethods,
    _crypto.SyncMethods,
    _documents.SyncMethods,
    _futures.SyncMethods,
    _streaming.SyncMethods,
    _crypto_trading_api.SyncMethods,
    _ipo.SyncMethods,
    SyncCore,
):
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
            _construct(self._state, timeout)
        except BaseException:
            self.close()
            raise


class AsyncClient(
    _request.AsyncMethods,
    _models.AsyncMethods,
    _sessions.AsyncMethods,
    _market_data.AsyncMethods,
    _accounts.AsyncMethods,
    _banking.AsyncMethods,
    _options.AsyncMethods,
    _stock_orders.AsyncMethods,
    _option_orders.AsyncMethods,
    _crypto.AsyncMethods,
    _documents.AsyncMethods,
    _futures.AsyncMethods,
    _streaming.AsyncMethods,
    _crypto_trading_api.AsyncMethods,
    _ipo.AsyncMethods,
    AsyncCore,
):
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
        _construct(self._state, timeout)


def client_doc(sections: Iterable[str]) -> str:
    """Join the slots' docstring sections, in the order given, skipping empty ones.

    Args:
        sections: Each slot's ``CLIENT_DOC``.

    Returns:
        The non-empty sections, separated by a blank line.
    """
    return "\n\n".join(section for section in sections if section)


def complete_doc(owner: object, **fragments: str) -> None:
    """Fill the placeholders of ``owner``'s docstring with the slots' fragments.

    The docstring is dedented first, so a section of several paragraphs lines up with the
    static text on every Python version (3.13 and later dedent docstrings when compiling).

    Args:
        owner: A class or function whose docstring holds ``{name}`` placeholders.
        **fragments: The text for each placeholder.
    """
    if owner.__doc__ is not None:
        owner.__doc__ = inspect.cleandoc(owner.__doc__).format(**fragments)


for _cls in (Client, AsyncClient):
    complete_doc(_cls, client_doc=client_doc(slot.CLIENT_DOC for slot in SLOTS))
    complete_doc(_cls.__init__, timeout_doc=_request.TIMEOUT_DOC)

check_members(Client, SyncCore, [slot.SyncMethods for slot in SLOTS])
check_members(AsyncClient, AsyncCore, [slot.AsyncMethods for slot in SLOTS])
