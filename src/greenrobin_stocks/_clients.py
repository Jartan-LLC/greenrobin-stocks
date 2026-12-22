"""``Client`` and ``AsyncClient``: the core bases joined with every slot, in slot order.

Each client derives from every slot's mixin, then its core base. The constructors build the
client's state, then call each slot's construction hook. The docstrings below are completed
at import from the slots' fragments, so a slot documents its own settings and rules from its
own files. ``greenrobin_stocks._core.seam`` says how a slot contributes.
"""

import inspect
import os
from collections.abc import Iterable, Mapping
from types import ModuleType
from typing import Unpack

import httpx2

from greenrobin_stocks import (
    _accounts,
    _banking,
    _crypto,
    _crypto_trading_api,
    _documents,
    _futures,
    _market_data,
    _models,
    _option_orders,
    _options,
    _order_export,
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
    _order_export,
    _futures,
    _streaming,
    _crypto_trading_api,
)


def _construct(
    state: ClientState,
    *,
    timeout: float,
    max_retries: int,
    **settings: Unpack[_sessions.SessionConstructArgs],
) -> None:
    # Each hook is read from its slot module when it runs, so a test can observe every call.
    # The settings go to the hooks the seam's ``construct`` entry names; the others get none.
    given: dict[ModuleType, Mapping[str, object]] = {
        _request: {"timeout": timeout, "max_retries": max_retries},
        _sessions: settings,
    }
    for slot in SLOTS:
        slot.construct(state, **given.get(slot, {}))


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
    _order_export.SyncMethods,
    _futures.SyncMethods,
    _streaming.SyncMethods,
    _crypto_trading_api.SyncMethods,
    SyncCore,
):
    """A Robinhood client whose methods block until their requests complete.

    Each client holds its own session headers, login state and settings, so several clients
    in one program never share them. A ``Client`` may be used from several threads at once.

    Call ``close()`` when done, or use the client in a ``with`` block, to close the streams
    it opened and the httpx2 client it built; an ``http_client`` you passed is left open for
    you to close. A client garbage-collected with a stream still open emits a
    ``ResourceWarning``.

    A Ctrl-C while ``stream_quotes`` opens its connection leaves the connection to the
    client's ``close()``, best effort: one landing inside the connection's construction, or
    just after it, can leave a connection the close doesn't end.

    The httpx2 client it builds verifies certificates against ``SSL_CERT_FILE`` or
    ``SSL_CERT_DIR`` when either is set, and otherwise against the system's certificate
    store. For other certificates, pass an ``http_client`` built with ``verify=`` set to an
    ``ssl.SSLContext``.

    {client_doc}
    """

    def __init__(  # noqa: PLR0913 -- every client setting is a constructor keyword (A-3)
        self,
        *,
        http_client: httpx2.Client | None = None,
        timeout: float = OMITTED,
        max_retries: int = _request.MAX_RETRIES,
        session_dir: str | os.PathLike[str] | None = None,
        session_name: str = "",
        store_session: bool = True,
        expires_in: int = 86400,
        scope: str = "internal",
        keep_alive_age: float | None = 86400,
    ) -> None:
        r"""Build a client, not logged in.

        The class docstring states the session settings, from ``session_dir`` to
        ``keep_alive_age``: each one's type, default and the values it refuses.

        Args:
            http_client: An ``httpx2.Client`` you built, for proxies, event hooks or a
                custom transport, used as given and never reconfigured. By default the
                client builds its own ``httpx2.Client``, which follows redirects.
            timeout: The client's request timeout, in seconds.{timeout_doc}
            max_retries: The client's retry limit.{max_retries_doc}
            session_dir: The directory the session file is kept in.
            session_name: A suffix added to the session file's name, holding no ``/``, no
                ``..`` and not the system's path separator (``\`` on Windows).
            store_session: Whether the session is stored in that file.
            expires_in: The token lifetime asked for, in seconds.
            scope: The token scope asked for.
            keep_alive_age: The keep-alive age, in seconds.

        Raises:
            TypeError: ``http_client`` is not an ``httpx2.Client``, or ``timeout``,
                ``max_retries`` or a session setting has a type it doesn't accept; the
                message names it.
            ValueError: ``timeout`` or ``max_retries`` is outside the range its entry above
                states, a session setting outside the range the class docstring states, or
                ``session_name`` holds ``/``, ``..`` or the system's path separator (``\``
                on Windows); the message names it.
            RuntimeError: ``session_dir`` names no directory and there is no home
                directory, or starts with a ``~`` or ``~user`` that can't be expanded.
        """
        self._state = new_sync_state(http_client)
        try:
            _construct(
                self._state,
                timeout=timeout,
                max_retries=max_retries,
                session_dir=session_dir,
                session_name=session_name,
                store_session=store_session,
                expires_in=expires_in,
                scope=scope,
                keep_alive_age=keep_alive_age,
            )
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
    _order_export.AsyncMethods,
    _futures.AsyncMethods,
    _streaming.AsyncMethods,
    _crypto_trading_api.AsyncMethods,
    AsyncCore,
):
    """A Robinhood client whose methods are coroutines, which never block the event loop.

    Each client holds its own session headers, login state and settings, so several clients
    in one program never share them. An ``AsyncClient`` is used from one event loop; for
    several threads, use a ``Client``.

    Await ``close()`` when done, or use the client in an ``async with`` block, to close the
    streams it opened and the httpx2 client it built; an ``http_client`` you passed is left
    open for you to close. A client garbage-collected with a stream still open emits a
    ``ResourceWarning``.

    A cancellation or a Ctrl-C while ``stream_quotes`` opens its connection leaves the
    connection to the client's ``close()``, best effort: a Ctrl-C landing inside the
    connection's construction, or just after it, can leave a connection the close doesn't end.

    The httpx2 client it builds verifies certificates against ``SSL_CERT_FILE`` or
    ``SSL_CERT_DIR`` when either is set, and otherwise against the system's certificate
    store. For other certificates, pass an ``http_client`` built with ``verify=`` set to an
    ``ssl.SSLContext``.

    {client_doc}
    """

    def __init__(  # noqa: PLR0913 -- every client setting is a constructor keyword (A-3)
        self,
        *,
        http_client: httpx2.AsyncClient | None = None,
        timeout: float = OMITTED,
        max_retries: int = _request.MAX_RETRIES,
        session_dir: str | os.PathLike[str] | None = None,
        session_name: str = "",
        store_session: bool = True,
        expires_in: int = 86400,
        scope: str = "internal",
        keep_alive_age: float | None = 86400,
    ) -> None:
        r"""Build a client, not logged in.

        The class docstring states the session settings, from ``session_dir`` to
        ``keep_alive_age``: each one's type, default and the values it refuses.

        Args:
            http_client: An ``httpx2.AsyncClient`` you built, for proxies, event hooks or a
                custom transport, used as given and never reconfigured. By default the
                client builds its own ``httpx2.AsyncClient``, which follows redirects.
            timeout: The client's request timeout, in seconds.{timeout_doc}
            max_retries: The client's retry limit.{max_retries_doc}
            session_dir: The directory the session file is kept in.
            session_name: A suffix added to the session file's name, holding no ``/``, no
                ``..`` and not the system's path separator (``\`` on Windows).
            store_session: Whether the session is stored in that file.
            expires_in: The token lifetime asked for, in seconds.
            scope: The token scope asked for.
            keep_alive_age: The keep-alive age, in seconds.

        Raises:
            TypeError: ``http_client`` is not an ``httpx2.AsyncClient``, or ``timeout``,
                ``max_retries`` or a session setting has a type it doesn't accept; the
                message names it.
            ValueError: ``timeout`` or ``max_retries`` is outside the range its entry above
                states, a session setting outside the range the class docstring states, or
                ``session_name`` holds ``/``, ``..`` or the system's path separator (``\``
                on Windows); the message names it.
            RuntimeError: ``session_dir`` names no directory and there is no home
                directory, or starts with a ``~`` or ``~user`` that can't be expanded.
        """
        # An own httpx2.AsyncClient has opened no connection yet, so a failing hook leaves
        # nothing to close (and close() is a coroutine this constructor can't await).
        self._state = new_async_state(http_client)
        _construct(
            self._state,
            timeout=timeout,
            max_retries=max_retries,
            session_dir=session_dir,
            session_name=session_name,
            store_session=store_session,
            expires_in=expires_in,
            scope=scope,
            keep_alive_age=keep_alive_age,
        )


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
    Trailing whitespace is dropped after filling, so an empty last section leaves no blank
    paragraph.

    Args:
        owner: A class or function whose docstring holds ``{name}`` placeholders.
        **fragments: The text for each placeholder.
    """
    if owner.__doc__ is not None:
        owner.__doc__ = inspect.cleandoc(owner.__doc__).format(**fragments).rstrip()


for _cls in (Client, AsyncClient):
    complete_doc(_cls, client_doc=client_doc(slot.CLIENT_DOC for slot in SLOTS))
    complete_doc(
        _cls.__init__,
        timeout_doc=_request.TIMEOUT_DOC,
        max_retries_doc=_request.MAX_RETRIES_DOC,
    )

check_members(Client, SyncCore, [slot.SyncMethods for slot in SLOTS])
check_members(AsyncClient, AsyncCore, [slot.AsyncMethods for slot in SLOTS])
