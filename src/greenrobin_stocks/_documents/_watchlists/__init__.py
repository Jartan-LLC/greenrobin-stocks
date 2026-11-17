"""Watchlists (CAP-013 Scopes 2 and 3): watchlist reads, then watchlist edits.

Created empty by Scope 1, the document list and downloads; Scope 2 of CAP-013's
architecture (``epm-1-ep-12-arm``) owns the reads and the symbol edits, then Scope 3 the
lists' creation, renaming and deletion. The slot's composition,
``greenrobin_stocks._documents``, is not theirs to edit: it already composes this
package's mixins and ``__all__``.

The methods of ``SyncMethods`` and ``AsyncMethods`` are each guarded and one line over a
routine: ``lists.py`` holds the routines every method shares, ``items.py`` the items
read. Scope 3 imports these package-private names from here: ``LISTS_URL``,
``ITEMS_URL``, ``check_name``, ``read_watchlists``, ``resolve_watchlist`` and
``list_id_of``. They are in no ``__all__``, so neither the package root nor the reference
page shows them.

This sub-package imports the stdlib, ``greenrobin_stocks._core``,
``greenrobin_stocks._request``, ``greenrobin_stocks._models.base`` and the market data
slot's root, ``greenrobin_stocks._market_data``; never the documents composition or
another sub-package.
"""

# The package-private names are bound with a redundant alias, the form type checkers and
# ruff's F401 read as an explicit re-export.

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._documents._watchlists.errors import (
    AmbiguousWatchlistError as AmbiguousWatchlistError,
)
from greenrobin_stocks._documents._watchlists.errors import (
    UnknownWatchlistError as UnknownWatchlistError,
)
from greenrobin_stocks._documents._watchlists.items import watchlist_items
from greenrobin_stocks._documents._watchlists.lists import ITEMS_URL as ITEMS_URL
from greenrobin_stocks._documents._watchlists.lists import LISTS_URL as LISTS_URL
from greenrobin_stocks._documents._watchlists.lists import check_name as check_name
from greenrobin_stocks._documents._watchlists.lists import list_id_of as list_id_of
from greenrobin_stocks._documents._watchlists.lists import read_watchlists as read_watchlists
from greenrobin_stocks._documents._watchlists.lists import (
    resolve_watchlist as resolve_watchlist,
)
from greenrobin_stocks._documents._watchlists.models import Watchlist as Watchlist
from greenrobin_stocks._documents._watchlists.models import WatchlistItem as WatchlistItem

# In the order the architecture fixes (SD-1), not sorted.
__all__: list[str] = [  # noqa: RUF022
    "Watchlist",
    "WatchlistItem",
    "UnknownWatchlistError",
    "AmbiguousWatchlistError",
]


class SyncMethods(SyncCore):
    """The watchlist methods on ``Client``."""

    @requires_login
    def get_all_watchlists(self) -> list[Watchlist]:
        """Read the login's watchlists, from every page of the lists.

        Sends one GET of the lists per page.

        Returns:
            Every watchlist, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A page's request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a page that
                can't be read, says how. No partial list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_watchlists(self._state))

    @requires_login
    def get_watchlist_by_name(self, name: str) -> list[WatchlistItem]:
        """Read the items of the watchlist named ``name``, from every page.

        Reads the lists first, then the items of the one list whose ``display_name`` is
        exactly ``name``, letter case and spaces included.

        Args:
            name: The list's name.

        Returns:
            The list's items, in Robinhood's order; ``[]`` when the list is empty.

        Raises:
            TypeError: ``name`` isn't a ``str``; nothing is sent.
            ValueError: ``name`` is empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            UnknownWatchlistError: No list has the name; only the lists were read.
            AmbiguousWatchlistError: Several lists have the name; only the lists were
                read.
            IncompleteResponseError: The matched list has no ``id``; only the lists were
                read.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a page that
                can't be read, says how. No partial list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(watchlist_items(self._state, name))


class AsyncMethods(AsyncCore):
    """The watchlist methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_watchlists(self) -> list[Watchlist]:
        """Read the login's watchlists, from every page of the lists.

        Sends one GET of the lists per page.

        Returns:
            Every watchlist, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A page's request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a page that
                can't be read, says how. No partial list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_watchlists(self._state))

    @requires_login
    async def get_watchlist_by_name(self, name: str) -> list[WatchlistItem]:
        """Read the items of the watchlist named ``name``, from every page.

        Reads the lists first, then the items of the one list whose ``display_name`` is
        exactly ``name``, letter case and spaces included.

        Args:
            name: The list's name.

        Returns:
            The list's items, in Robinhood's order; ``[]`` when the list is empty.

        Raises:
            TypeError: ``name`` isn't a ``str``; nothing is sent.
            ValueError: ``name`` is empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            UnknownWatchlistError: No list has the name; only the lists were read.
            AmbiguousWatchlistError: Several lists have the name; only the lists were
                read.
            IncompleteResponseError: The matched list has no ``id``; only the lists were
                read.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a page that
                can't be read, says how. No partial list is returned.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(watchlist_items(self._state, name))
