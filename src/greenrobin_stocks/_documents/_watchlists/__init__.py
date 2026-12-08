"""Watchlists: watchlist reads, then watchlist edits.

The sub-package holds the reads, the symbol edits, and the lists' creation, renaming and
deletion.

The methods of ``SyncMethods`` and ``AsyncMethods`` are each guarded and one line over a
routine: ``lists.py`` holds the routines every method shares, ``items.py`` the items read,
``edits.py`` the symbol edits, and ``management.py`` the lists' creation, renaming and
deletion. Each module imports the shared routines from ``lists.py``, not from this root: the
root imports those modules while it initialises.
"""

# The exported names are bound with a redundant alias, the form type checkers and ruff's F401
# read as an explicit re-export.

from collections.abc import Iterable

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._documents._watchlists.edits import edit_symbols
from greenrobin_stocks._documents._watchlists.errors import (
    AmbiguousWatchlistError as AmbiguousWatchlistError,
)
from greenrobin_stocks._documents._watchlists.errors import (
    UnknownSymbolsError as UnknownSymbolsError,
)
from greenrobin_stocks._documents._watchlists.errors import (
    UnknownWatchlistError as UnknownWatchlistError,
)
from greenrobin_stocks._documents._watchlists.items import watchlist_items
from greenrobin_stocks._documents._watchlists.lists import read_watchlists
from greenrobin_stocks._documents._watchlists.management import (
    create_list,
    delete_list,
    rename_list,
)
from greenrobin_stocks._documents._watchlists.models import Watchlist as Watchlist
from greenrobin_stocks._documents._watchlists.models import WatchlistEdit as WatchlistEdit
from greenrobin_stocks._documents._watchlists.models import WatchlistItem as WatchlistItem

# In a fixed order, not sorted.
__all__: list[str] = [  # noqa: RUF022
    "Watchlist",
    "WatchlistItem",
    "WatchlistEdit",
    "UnknownWatchlistError",
    "AmbiguousWatchlistError",
    "UnknownSymbolsError",
]

_DEFAULT_LIST = "My First List"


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
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list or an item holds a value a field can't read. Only the matched list
                is read into a model, so another list stops nothing.
        """
        return self._run(watchlist_items(self._state, name))

    @requires_login
    def post_symbols_to_watchlist(
        self, input_symbols: str | Iterable[str], *, name: str = _DEFAULT_LIST
    ) -> list[WatchlistEdit | None]:
        """Add the symbols to the watchlist named ``name``: one POST per symbol.

        Reads the lists and the symbols' quotes first, then sends one POST per distinct
        symbol, in the order first asked. Nothing is posted until the list and every
        symbol are known. Symbols are trimmed and upper-cased, as ``get_quotes`` takes
        them.

        Args:
            input_symbols: One symbol, or an iterable of symbols.
            name: The list's name, matched exactly against its ``display_name``.

        Returns:
            Robinhood's reply to each POST, in order, or ``None`` for a reply with no
            body; ``[]`` with nothing sent when ``input_symbols`` is empty.

        Raises:
            TypeError: ``input_symbols``, one of its items or ``name`` isn't a ``str``;
                nothing is sent.
            ValueError: A symbol is empty after trimming or holds a comma, or ``name`` is
                empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            UnknownWatchlistError: No list has the name; nothing is posted. Not checked
                when ``input_symbols`` is empty.
            AmbiguousWatchlistError: Several lists have the name; nothing is posted. Not
                checked when ``input_symbols`` is empty.
            UnknownSymbolsError: Robinhood doesn't know some symbols, which it names;
                nothing is posted, not even for the symbols it knows.
            IncompleteResponseError: The list has no ``id``, or a symbol's quote no
                instrument; nothing is posted.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, says how. A failed POST is
                not sent again, except for the request path's one resend after a 401,
                and no later symbol is sent; the symbols already added stay added.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is posted. Or a POST's
                reply isn't a JSON object; that symbol was sent, and no later one is.
        """
        return self._run(edit_symbols(self._state, input_symbols, name=name, operation="create"))

    @requires_login
    def delete_symbols_from_watchlist(
        self, input_symbols: str | Iterable[str], *, name: str = _DEFAULT_LIST
    ) -> list[WatchlistEdit | None]:
        """Remove the symbols from the watchlist named ``name``: one POST per symbol.

        Reads the lists and the symbols' quotes first, then sends one POST per distinct
        symbol, in the order first asked. Nothing is posted until the list and every
        symbol are known. Symbols are trimmed and upper-cased, as ``get_quotes`` takes
        them.

        Args:
            input_symbols: One symbol, or an iterable of symbols.
            name: The list's name, matched exactly against its ``display_name``.

        Returns:
            Robinhood's reply to each POST, in order, or ``None`` for a reply with no
            body; ``[]`` with nothing sent when ``input_symbols`` is empty.

        Raises:
            TypeError: ``input_symbols``, one of its items or ``name`` isn't a ``str``;
                nothing is sent.
            ValueError: A symbol is empty after trimming or holds a comma, or ``name`` is
                empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            UnknownWatchlistError: No list has the name; nothing is posted. Not checked
                when ``input_symbols`` is empty.
            AmbiguousWatchlistError: Several lists have the name; nothing is posted. Not
                checked when ``input_symbols`` is empty.
            UnknownSymbolsError: Robinhood doesn't know some symbols, which it names;
                nothing is posted, not even for the symbols it knows.
            IncompleteResponseError: The list has no ``id``, or a symbol's quote no
                instrument; nothing is posted.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, says how. A failed POST is
                not sent again, except for the request path's one resend after a 401,
                and no later symbol is sent; the symbols already removed stay removed.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is posted. Or a POST's
                reply isn't a JSON object; that symbol was sent, and no later one is.
        """
        return self._run(edit_symbols(self._state, input_symbols, name=name, operation="delete"))

    @requires_login
    def create_watchlist(self, name: str) -> Watchlist:
        """Create a watchlist named ``name``.

        Reads the user's profile (``user/``) for the owner's id, then sends one POST to
        ``midlands/lists/`` with the name and the owner. The name is sent as given. The method
        doesn't check for another list with the name; whether Robinhood accepts a duplicate
        isn't known.

        Args:
            name: The new list's name.

        Returns:
            The created list, as Robinhood sends it back.

        Raises:
            TypeError: ``name`` isn't a ``str``; nothing is sent.
            ValueError: ``name`` is empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            IncompleteResponseError: The profile has no ``id``; nothing is posted.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, says how. A failed POST is
                not sent again, except for the request path's one resend after a 401.
            UnreadableFieldError: The profile or the POST's reply can't be read. After
                the POST, the list may exist even though the call raised.
        """
        return self._run(create_list(self._state, name))

    @requires_login
    def rename_watchlist(self, name: str, new_name: str) -> Watchlist | None:
        """Rename the watchlist named ``name`` to ``new_name``.

        Reads the lists, then sends one PATCH of the one list whose ``display_name`` is
        exactly ``name``, with ``new_name`` as its display name. The method doesn't check for
        another list named ``new_name``; whether Robinhood accepts a duplicate isn't known.

        Args:
            name: The list's name, matched exactly against its ``display_name``.
            new_name: The list's new name, sent as given.

        Returns:
            The renamed list, as Robinhood sends it back, or ``None`` for a reply with no
            body.

        Raises:
            TypeError: ``name`` or ``new_name`` isn't a ``str``; nothing is sent.
            ValueError: ``name`` or ``new_name`` is empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            UnknownWatchlistError: No list has the name; nothing is changed.
            AmbiguousWatchlistError: Several lists have the name; nothing is changed.
            IncompleteResponseError: The matched list has no ``id``; nothing is changed.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, says how. A failed PATCH is
                not sent again, except for the request path's one resend after a 401.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is changed. Or the PATCH's
                reply isn't a JSON object; the list may have been renamed.
        """
        return self._run(rename_list(self._state, name, new_name))

    @requires_login
    def delete_watchlist(self, name: str) -> Watchlist | None:
        """Delete the watchlist named ``name``.

        Reads the lists, then sends one DELETE, with no body, of the one list whose
        ``display_name`` is exactly ``name``.

        Args:
            name: The list's name, matched exactly against its ``display_name``.

        Returns:
            ``None`` for a reply with no body, or the deleted list, as Robinhood sends it
            back.

        Raises:
            TypeError: ``name`` isn't a ``str``; nothing is sent.
            ValueError: ``name`` is empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            UnknownWatchlistError: No list has the name; nothing is deleted.
            AmbiguousWatchlistError: Several lists have the name; nothing is deleted.
            IncompleteResponseError: The matched list has no ``id``; nothing is deleted.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, says how. A failed DELETE is
                not sent again, except for the request path's one resend after a 401.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is deleted. Or the DELETE's
                reply isn't a JSON object; the list may have been deleted.
        """
        return self._run(delete_list(self._state, name))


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
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list or an item holds a value a field can't read. Only the matched list
                is read into a model, so another list stops nothing.
        """
        return await self._run(watchlist_items(self._state, name))

    @requires_login
    async def post_symbols_to_watchlist(
        self, input_symbols: str | Iterable[str], *, name: str = _DEFAULT_LIST
    ) -> list[WatchlistEdit | None]:
        """Add the symbols to the watchlist named ``name``: one POST per symbol.

        Reads the lists and the symbols' quotes first, then sends one POST per distinct
        symbol, in the order first asked. Nothing is posted until the list and every
        symbol are known. Symbols are trimmed and upper-cased, as ``get_quotes`` takes
        them.

        Args:
            input_symbols: One symbol, or an iterable of symbols.
            name: The list's name, matched exactly against its ``display_name``.

        Returns:
            Robinhood's reply to each POST, in order, or ``None`` for a reply with no
            body; ``[]`` with nothing sent when ``input_symbols`` is empty.

        Raises:
            TypeError: ``input_symbols``, one of its items or ``name`` isn't a ``str``;
                nothing is sent.
            ValueError: A symbol is empty after trimming or holds a comma, or ``name`` is
                empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            UnknownWatchlistError: No list has the name; nothing is posted. Not checked
                when ``input_symbols`` is empty.
            AmbiguousWatchlistError: Several lists have the name; nothing is posted. Not
                checked when ``input_symbols`` is empty.
            UnknownSymbolsError: Robinhood doesn't know some symbols, which it names;
                nothing is posted, not even for the symbols it knows.
            IncompleteResponseError: The list has no ``id``, or a symbol's quote no
                instrument; nothing is posted.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, says how. A failed POST is
                not sent again, except for the request path's one resend after a 401,
                and no later symbol is sent; the symbols already added stay added.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is posted. Or a POST's
                reply isn't a JSON object; that symbol was sent, and no later one is.
        """
        return await self._run(
            edit_symbols(self._state, input_symbols, name=name, operation="create")
        )

    @requires_login
    async def delete_symbols_from_watchlist(
        self, input_symbols: str | Iterable[str], *, name: str = _DEFAULT_LIST
    ) -> list[WatchlistEdit | None]:
        """Remove the symbols from the watchlist named ``name``: one POST per symbol.

        Reads the lists and the symbols' quotes first, then sends one POST per distinct
        symbol, in the order first asked. Nothing is posted until the list and every
        symbol are known. Symbols are trimmed and upper-cased, as ``get_quotes`` takes
        them.

        Args:
            input_symbols: One symbol, or an iterable of symbols.
            name: The list's name, matched exactly against its ``display_name``.

        Returns:
            Robinhood's reply to each POST, in order, or ``None`` for a reply with no
            body; ``[]`` with nothing sent when ``input_symbols`` is empty.

        Raises:
            TypeError: ``input_symbols``, one of its items or ``name`` isn't a ``str``;
                nothing is sent.
            ValueError: A symbol is empty after trimming or holds a comma, or ``name`` is
                empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            UnknownWatchlistError: No list has the name; nothing is posted. Not checked
                when ``input_symbols`` is empty.
            AmbiguousWatchlistError: Several lists have the name; nothing is posted. Not
                checked when ``input_symbols`` is empty.
            UnknownSymbolsError: Robinhood doesn't know some symbols, which it names;
                nothing is posted, not even for the symbols it knows.
            IncompleteResponseError: The list has no ``id``, or a symbol's quote no
                instrument; nothing is posted.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, says how. A failed POST is
                not sent again, except for the request path's one resend after a 401,
                and no later symbol is sent; the symbols already removed stay removed.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is posted. Or a POST's
                reply isn't a JSON object; that symbol was sent, and no later one is.
        """
        return await self._run(
            edit_symbols(self._state, input_symbols, name=name, operation="delete")
        )

    @requires_login
    async def create_watchlist(self, name: str) -> Watchlist:
        """Create a watchlist named ``name``.

        Reads the user's profile (``user/``) for the owner's id, then sends one POST to
        ``midlands/lists/`` with the name and the owner. The name is sent as given. The method
        doesn't check for another list with the name; whether Robinhood accepts a duplicate
        isn't known.

        Args:
            name: The new list's name.

        Returns:
            The created list, as Robinhood sends it back.

        Raises:
            TypeError: ``name`` isn't a ``str``; nothing is sent.
            ValueError: ``name`` is empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            IncompleteResponseError: The profile has no ``id``; nothing is posted.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, says how. A failed POST is
                not sent again, except for the request path's one resend after a 401.
            UnreadableFieldError: The profile or the POST's reply can't be read. After
                the POST, the list may exist even though the call raised.
        """
        return await self._run(create_list(self._state, name))

    @requires_login
    async def rename_watchlist(self, name: str, new_name: str) -> Watchlist | None:
        """Rename the watchlist named ``name`` to ``new_name``.

        Reads the lists, then sends one PATCH of the one list whose ``display_name`` is
        exactly ``name``, with ``new_name`` as its display name. The method doesn't check for
        another list named ``new_name``; whether Robinhood accepts a duplicate isn't known.

        Args:
            name: The list's name, matched exactly against its ``display_name``.
            new_name: The list's new name, sent as given.

        Returns:
            The renamed list, as Robinhood sends it back, or ``None`` for a reply with no
            body.

        Raises:
            TypeError: ``name`` or ``new_name`` isn't a ``str``; nothing is sent.
            ValueError: ``name`` or ``new_name`` is empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            UnknownWatchlistError: No list has the name; nothing is changed.
            AmbiguousWatchlistError: Several lists have the name; nothing is changed.
            IncompleteResponseError: The matched list has no ``id``; nothing is changed.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, says how. A failed PATCH is
                not sent again, except for the request path's one resend after a 401.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is changed. Or the PATCH's
                reply isn't a JSON object; the list may have been renamed.
        """
        return await self._run(rename_list(self._state, name, new_name))

    @requires_login
    async def delete_watchlist(self, name: str) -> Watchlist | None:
        """Delete the watchlist named ``name``.

        Reads the lists, then sends one DELETE, with no body, of the one list whose
        ``display_name`` is exactly ``name``.

        Args:
            name: The list's name, matched exactly against its ``display_name``.

        Returns:
            ``None`` for a reply with no body, or the deleted list, as Robinhood sends it
            back.

        Raises:
            TypeError: ``name`` isn't a ``str``; nothing is sent.
            ValueError: ``name`` is empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            UnknownWatchlistError: No list has the name; nothing is deleted.
            AmbiguousWatchlistError: Several lists have the name; nothing is deleted.
            IncompleteResponseError: The matched list has no ``id``; nothing is deleted.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, says how. A failed DELETE is
                not sent again, except for the request path's one resend after a 401.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is deleted. Or the DELETE's
                reply isn't a JSON object; the list may have been deleted.
        """
        return await self._run(delete_list(self._state, name))
