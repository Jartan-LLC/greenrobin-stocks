"""Watchlists: watchlist reads, then watchlist edits.

The sub-package holds the reads, the symbol edits, and the lists' creation, renaming and
deletion.

The methods of ``SyncMethods`` and ``AsyncMethods`` are each guarded and one line over a
routine: ``lists.py`` holds the routines every method shares, ``items.py`` the items read,
``edits.py`` the symbol edits, and ``management.py`` the lists' creation, renaming and
deletion. Each module imports the shared routines from ``lists.py``, not from this root: the
root imports those modules while it initialises.
"""

# Re-exported in the form greenrobin_stocks._core.seam describes.

from collections.abc import Iterable

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._documents._watchlists.edits import edit_symbols
from greenrobin_stocks._documents._watchlists.errors import (
    AmbiguousWatchlistError as AmbiguousWatchlistError,
    SymbolsNotInWatchlistError as SymbolsNotInWatchlistError,
    UnknownSymbolsError as UnknownSymbolsError,
    UnknownWatchlistError as UnknownWatchlistError,
    WatchlistKindError as WatchlistKindError,
)
from greenrobin_stocks._documents._watchlists.items import option_watchlist_items, watchlist_items
from greenrobin_stocks._documents._watchlists.lists import read_watchlists
from greenrobin_stocks._documents._watchlists.management import (
    create_list,
    delete_list,
    rename_list,
)
from greenrobin_stocks._documents._watchlists.models import (
    OptionWatchlistItem as OptionWatchlistItem,
    Watchlist as Watchlist,
    WatchlistEdit as WatchlistEdit,
    WatchlistItem as WatchlistItem,
)

# In a fixed order, not sorted.
__all__: list[str] = [  # noqa: RUF022
    "Watchlist",
    "WatchlistItem",
    "OptionWatchlistItem",
    "WatchlistEdit",
    "UnknownWatchlistError",
    "AmbiguousWatchlistError",
    "WatchlistKindError",
    "UnknownSymbolsError",
    "SymbolsNotInWatchlistError",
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
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_watchlists(self._state))

    @requires_login
    def get_watchlist_by_name(self, name: str) -> list[WatchlistItem]:
        """Read the items of the watchlist named ``name``, from every page.

        The list's ``display_name`` must be exactly ``name``, letter case and spaces included.
        An options watchlist is a ``Watchlist`` from ``get_all_watchlists`` whose
        ``.raw["allowed_object_types"]`` is exactly ``["option_strategy"]``.

        Args:
            name: The list's name.

        Returns:
            The list's items, in Robinhood's order; ``[]`` when the list is empty.

        Raises:
            TypeError: ``name`` isn't a ``str``.
            ValueError: ``name`` is empty.
            LoginRequiredError: The client isn't logged in.
            UnknownWatchlistError: No list has the name.
            AmbiguousWatchlistError: Several lists have the name.
            WatchlistKindError: The list is an options watchlist.
            IncompleteResponseError: The matched list has no ``id``.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list or an item holds a value a field can't read.
        """
        return self._run(watchlist_items(self._state, name))

    @requires_login
    def get_option_watchlist_by_name(self, name: str) -> list[OptionWatchlistItem]:
        """Read the items of the options watchlist named ``name``, from every page.

        The list's ``display_name`` must be exactly ``name``, letter case and spaces included.
        An options watchlist is a ``Watchlist`` from ``get_all_watchlists`` whose
        ``.raw["allowed_object_types"]`` is exactly ``["option_strategy"]``.

        Args:
            name: The list's name.

        Returns:
            The list's items, in Robinhood's order; ``[]`` when the list is empty.

        Raises:
            TypeError: ``name`` isn't a ``str``.
            ValueError: ``name`` is empty.
            LoginRequiredError: The client isn't logged in.
            UnknownWatchlistError: No list has the name.
            AmbiguousWatchlistError: Several lists have the name.
            WatchlistKindError: The list isn't an options watchlist.
            IncompleteResponseError: The matched list has no ``id``.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list or an item holds a value a field can't read.
        """
        return self._run(option_watchlist_items(self._state, name))

    @requires_login
    def post_symbols_to_watchlist(
        self, input_symbols: str | Iterable[str], *, name: str
    ) -> list[WatchlistEdit | None]:
        """Add the symbols to the watchlist named ``name``: one POST per symbol.

        Nothing is posted until the list and every symbol are known; then one POST is sent
        per distinct symbol, in the order first asked. Symbols are trimmed and upper-cased,
        as ``get_quotes`` takes them.

        Args:
            input_symbols: One symbol, or an iterable of symbols.
            name: The list's name, matched exactly against its ``display_name``. Required:
                the edits have no default list.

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
            WatchlistKindError: The list is an options watchlist; nothing is posted. Not
                checked when ``input_symbols`` is empty.
            UnknownSymbolsError: Robinhood doesn't know some symbols, which it names;
                nothing is posted, not even for the symbols it knows.
            IncompleteResponseError: The list has no ``id``, or a symbol's quote has no
                ``instrument_id``; nothing is posted.
            RequestFailedError: A request failed; no later symbol is sent, and the symbols
                already added stay added. After an answered POST, the error carries a note,
                added last, naming those symbols.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or the quotes read's answer doesn't match its symbols one to one; nothing
                is posted.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list or a symbol's quote holds a value a field can't read; nothing is
                posted. Or a POST's reply isn't a JSON object; that symbol was sent, and no
                later one is. After an answered POST, the error carries the same note.
        """
        return self._run(edit_symbols(self._state, input_symbols, name=name, operation="create"))

    @requires_login
    def delete_symbols_from_watchlist(
        self, input_symbols: str | Iterable[str], *, name: str
    ) -> list[WatchlistEdit | None]:
        """Remove the symbols from the watchlist named ``name``: one POST per item it holds.

        Nothing is posted until the list and the items it holds under every symbol are known.
        The list's items are read once, every page; an item is held under a symbol when it is
        an instrument whose ``symbol`` is that symbol, so a symbol with no quote today, such as
        a delisted ticker's, is removed all the same. Then one POST is sent per held item:
        symbols in the order first asked, each symbol's items in the list's order, and an
        instrument the list holds twice once. Symbols are trimmed and upper-cased, as
        ``get_quotes`` takes them.

        Args:
            input_symbols: One symbol, or an iterable of symbols.
            name: The list's name, matched exactly against its ``display_name``. Required:
                the edits have no default list.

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
            WatchlistKindError: The list is an options watchlist; nothing is posted. Not
                checked when ``input_symbols`` is empty.
            SymbolsNotInWatchlistError: The list holds no item under some symbols, which
                it names; nothing is posted, not even for the symbols it holds.
            IncompleteResponseError: The list has no ``id``, or an item held under a
                symbol has no ``object_id``; nothing is posted.
            RequestFailedError: A request failed; no later item is sent, and the items
                already removed stay removed. After an answered POST, the error carries a
                note, added last, naming the symbols already removed, and a symbol only
                some of whose items were removed as partly removed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                nothing is posted.
            UnreadableFieldError: A list's ``display_name`` isn't text, the matched list
                holds a value a field can't read, or an item's ``symbol``, ``object_type``
                or ``object_id`` isn't text; nothing is posted. Or a POST's reply isn't a
                JSON object; that item was sent, and no later one is. After an answered
                POST, the error carries the same note.
        """
        return self._run(edit_symbols(self._state, input_symbols, name=name, operation="delete"))

    @requires_login
    def create_watchlist(self, name: str) -> Watchlist:
        """Create a watchlist named ``name``.

        The name is sent as given. The method doesn't check for another list with the name;
        whether Robinhood accepts a duplicate isn't known.

        Args:
            name: The new list's name.

        Returns:
            The created list, as Robinhood sends it back.

        Raises:
            TypeError: ``name`` isn't a ``str``; nothing is sent.
            ValueError: ``name`` is empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            IncompleteResponseError: The user's profile, read for the list's owner, has no
                ``id``; nothing is posted.
            RequestFailedError: A request failed.
            UnexpectedResponseError: The POST's reply has no body, isn't a JSON object, or has
                no ``id``. The list may have been created: ``body`` holds the reply, and the
                message says to read the lists before creating it again.
            UnreadableFieldError: The profile can't be read; nothing is posted.
        """
        return self._run(create_list(self._state, name))

    @requires_login
    def rename_watchlist(self, name: str, new_name: str) -> Watchlist | None:
        """Rename the watchlist named ``name`` to ``new_name``.

        The method doesn't check for another list named ``new_name``; whether Robinhood
        accepts a duplicate isn't known.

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
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                nothing is changed.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is changed. Or the PATCH's
                reply isn't a JSON object; the list may have been renamed.
        """
        return self._run(rename_list(self._state, name, new_name))

    @requires_login
    def delete_watchlist(self, name: str) -> Watchlist | None:
        """Delete the watchlist named ``name``.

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
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                nothing is deleted.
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
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_watchlists(self._state))

    @requires_login
    async def get_watchlist_by_name(self, name: str) -> list[WatchlistItem]:
        """Read the items of the watchlist named ``name``, from every page.

        The list's ``display_name`` must be exactly ``name``, letter case and spaces included.
        An options watchlist is a ``Watchlist`` from ``get_all_watchlists`` whose
        ``.raw["allowed_object_types"]`` is exactly ``["option_strategy"]``.

        Args:
            name: The list's name.

        Returns:
            The list's items, in Robinhood's order; ``[]`` when the list is empty.

        Raises:
            TypeError: ``name`` isn't a ``str``.
            ValueError: ``name`` is empty.
            LoginRequiredError: The client isn't logged in.
            UnknownWatchlistError: No list has the name.
            AmbiguousWatchlistError: Several lists have the name.
            WatchlistKindError: The list is an options watchlist.
            IncompleteResponseError: The matched list has no ``id``.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list or an item holds a value a field can't read.
        """
        return await self._run(watchlist_items(self._state, name))

    @requires_login
    async def get_option_watchlist_by_name(self, name: str) -> list[OptionWatchlistItem]:
        """Read the items of the options watchlist named ``name``, from every page.

        The list's ``display_name`` must be exactly ``name``, letter case and spaces included.
        An options watchlist is a ``Watchlist`` from ``get_all_watchlists`` whose
        ``.raw["allowed_object_types"]`` is exactly ``["option_strategy"]``.

        Args:
            name: The list's name.

        Returns:
            The list's items, in Robinhood's order; ``[]`` when the list is empty.

        Raises:
            TypeError: ``name`` isn't a ``str``.
            ValueError: ``name`` is empty.
            LoginRequiredError: The client isn't logged in.
            UnknownWatchlistError: No list has the name.
            AmbiguousWatchlistError: Several lists have the name.
            WatchlistKindError: The list isn't an options watchlist.
            IncompleteResponseError: The matched list has no ``id``.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list or an item holds a value a field can't read.
        """
        return await self._run(option_watchlist_items(self._state, name))

    @requires_login
    async def post_symbols_to_watchlist(
        self, input_symbols: str | Iterable[str], *, name: str
    ) -> list[WatchlistEdit | None]:
        """Add the symbols to the watchlist named ``name``: one POST per symbol.

        Nothing is posted until the list and every symbol are known; then one POST is sent
        per distinct symbol, in the order first asked. Symbols are trimmed and upper-cased,
        as ``get_quotes`` takes them.

        Args:
            input_symbols: One symbol, or an iterable of symbols.
            name: The list's name, matched exactly against its ``display_name``. Required:
                the edits have no default list.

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
            WatchlistKindError: The list is an options watchlist; nothing is posted. Not
                checked when ``input_symbols`` is empty.
            UnknownSymbolsError: Robinhood doesn't know some symbols, which it names;
                nothing is posted, not even for the symbols it knows.
            IncompleteResponseError: The list has no ``id``, or a symbol's quote has no
                ``instrument_id``; nothing is posted.
            RequestFailedError: A request failed; no later symbol is sent, and the symbols
                already added stay added. After an answered POST, the error carries a note,
                added last, naming those symbols.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or the quotes read's answer doesn't match its symbols one to one; nothing
                is posted.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list or a symbol's quote holds a value a field can't read; nothing is
                posted. Or a POST's reply isn't a JSON object; that symbol was sent, and no
                later one is. After an answered POST, the error carries the same note.
        """
        return await self._run(
            edit_symbols(self._state, input_symbols, name=name, operation="create")
        )

    @requires_login
    async def delete_symbols_from_watchlist(
        self, input_symbols: str | Iterable[str], *, name: str
    ) -> list[WatchlistEdit | None]:
        """Remove the symbols from the watchlist named ``name``: one POST per item it holds.

        Nothing is posted until the list and the items it holds under every symbol are known.
        The list's items are read once, every page; an item is held under a symbol when it is
        an instrument whose ``symbol`` is that symbol, so a symbol with no quote today, such as
        a delisted ticker's, is removed all the same. Then one POST is sent per held item:
        symbols in the order first asked, each symbol's items in the list's order, and an
        instrument the list holds twice once. Symbols are trimmed and upper-cased, as
        ``get_quotes`` takes them.

        Args:
            input_symbols: One symbol, or an iterable of symbols.
            name: The list's name, matched exactly against its ``display_name``. Required:
                the edits have no default list.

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
            WatchlistKindError: The list is an options watchlist; nothing is posted. Not
                checked when ``input_symbols`` is empty.
            SymbolsNotInWatchlistError: The list holds no item under some symbols, which
                it names; nothing is posted, not even for the symbols it holds.
            IncompleteResponseError: The list has no ``id``, or an item held under a
                symbol has no ``object_id``; nothing is posted.
            RequestFailedError: A request failed; no later item is sent, and the items
                already removed stay removed. After an answered POST, the error carries a
                note, added last, naming the symbols already removed, and a symbol only
                some of whose items were removed as partly removed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                nothing is posted.
            UnreadableFieldError: A list's ``display_name`` isn't text, the matched list
                holds a value a field can't read, or an item's ``symbol``, ``object_type``
                or ``object_id`` isn't text; nothing is posted. Or a POST's reply isn't a
                JSON object; that item was sent, and no later one is. After an answered
                POST, the error carries the same note.
        """
        return await self._run(
            edit_symbols(self._state, input_symbols, name=name, operation="delete")
        )

    @requires_login
    async def create_watchlist(self, name: str) -> Watchlist:
        """Create a watchlist named ``name``.

        The name is sent as given. The method doesn't check for another list with the name;
        whether Robinhood accepts a duplicate isn't known.

        Args:
            name: The new list's name.

        Returns:
            The created list, as Robinhood sends it back.

        Raises:
            TypeError: ``name`` isn't a ``str``; nothing is sent.
            ValueError: ``name`` is empty; nothing is sent.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            IncompleteResponseError: The user's profile, read for the list's owner, has no
                ``id``; nothing is posted.
            RequestFailedError: A request failed.
            UnexpectedResponseError: The POST's reply has no body, isn't a JSON object, or has
                no ``id``. The list may have been created: ``body`` holds the reply, and the
                message says to read the lists before creating it again.
            UnreadableFieldError: The profile can't be read; nothing is posted.
        """
        return await self._run(create_list(self._state, name))

    @requires_login
    async def rename_watchlist(self, name: str, new_name: str) -> Watchlist | None:
        """Rename the watchlist named ``name`` to ``new_name``.

        The method doesn't check for another list named ``new_name``; whether Robinhood
        accepts a duplicate isn't known.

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
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                nothing is changed.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is changed. Or the PATCH's
                reply isn't a JSON object; the list may have been renamed.
        """
        return await self._run(rename_list(self._state, name, new_name))

    @requires_login
    async def delete_watchlist(self, name: str) -> Watchlist | None:
        """Delete the watchlist named ``name``.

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
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts;
                nothing is deleted.
            UnreadableFieldError: A list's ``display_name`` isn't text, or the matched
                list holds a value a field can't read; nothing is deleted. Or the DELETE's
                reply isn't a JSON object; the list may have been deleted.
        """
        return await self._run(delete_list(self._state, name))
