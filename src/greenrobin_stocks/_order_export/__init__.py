"""The completed-orders export slot: completed stock, option and crypto orders as CSV.

It fills the slot names ``SyncMethods``, ``AsyncMethods``, ``__all__``, ``construct`` and
``CLIENT_DOC`` by the contract ``greenrobin_stocks._core.seam`` states, and exports nothing.
"""

import os
from collections.abc import Sequence
from pathlib import Path

from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore, requires_login
from greenrobin_stocks._order_export.routines import (
    crypto_export,
    option_export,
    stock_export,
)

__all__: list[str] = []

CLIENT_DOC = ""


class SyncMethods(SyncCore):
    """The CSV export methods on ``Client``."""

    @requires_login
    def export_completed_stock_orders(
        self,
        dir_path: str | os.PathLike[str],
        *,
        file_name: str | os.PathLike[str] | None = None,
        account_number: str | Sequence[str] | None = None,
    ) -> Path:
        """Write the completed stock orders to a CSV under ``dir_path``.

        The file is ``dir_path`` joined with the name: ``file_name`` with its last suffix
        replaced by ``.csv`` (``.csv`` added when it has none), or, when ``file_name`` is
        ``None`` or ``""``, ``stock_orders_<Mon-DD-YYYY>.csv`` from today's local date. A
        ``file_name`` may hold folders, which must exist, but can't leave ``dir_path``. A file
        already there is replaced whole and keeps its mode: a write that fails, on a full disk
        or by an interrupt say, leaves it as it was. The new file is written beside it and
        renamed over it, so the folder must accept a new file.

        The columns are ``symbol``, ``date``, ``order_type``, ``side``, ``fees``, ``quantity``,
        ``average_price`` and ``account_number``. Account by account, in the order given, and each
        account's orders in history order, a ``filled`` order with no ``cancel`` gets one row
        (``date`` is its ``last_transaction_at``), and a ``cancelled`` order gets one row per fill
        (the fill's ``timestamp``, ``quantity`` and ``price``; the order's ``fees`` on the first
        fill's row and ``0`` on each later one, so the column sums to the orders' fees); no other
        order is written. Each cell but those ``0`` fees and the last is the value as Robinhood sent
        it; a field it left out or sent as ``null`` is an empty cell. The last cell,
        ``account_number``, is the account the order's ``account`` URL names, as the account listing
        spells it, whatever letter case the order uses. It is never empty: an order it writes that
        names no account raises before the file is written.

        Every order and symbol is read before the file is written: when a read fails, the
        call raises, no file is written, and a file already at the path is left untouched.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.
            account_number: The account or accounts to export; ``None`` exports the default
                account.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument has the wrong type, such as an ``account_number`` that is a set
                or a generator.
            ValueError: An argument's value is invalid, such as an empty ``account_number``
                sequence, an empty ``dir_path``, or a ``file_name`` with a root, a drive or a ``..``
                part, or with no name to put ``.csv`` on: ``"."``, ``".."``, ``".csv"`` in any
                letter case, or one ending in a separator. Also raised, once the listing is read,
                for an account number that isn't one of the listed accounts; a sequence's entry is
                named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is created.
            OSError: Before any request, the path names a directory (``IsADirectoryError``), a
                FIFO or another file that isn't a regular file, or a file the user can't write; or
                the file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: An order the export may write, or the account listing, holds a
                value that can't be read, such as an order's ``state`` that isn't text or a
                default account with no number.
            IncompleteResponseError: A matched instrument has no ``symbol``, or an order
                to read by URL has no ``instrument``.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts,
                or an order it writes is of an account not asked for, or names none; or a batch of
                instruments doesn't match its ids one to one; or an order's ``instrument`` isn't a
                Robinhood instrument URL, raised before that URL is read, with the order as
                ``body``.
        """
        return self._run(
            stock_export(self._state, dir_path, file_name=file_name, account_number=account_number)
        )

    @requires_login
    def export_completed_option_orders(
        self,
        dir_path: str | os.PathLike[str],
        *,
        file_name: str | os.PathLike[str] | None = None,
        account_number: str | Sequence[str] | None = None,
    ) -> Path:
        """Write the completed option orders to a CSV under ``dir_path``.

        The file is named and written under ``dir_path`` as ``export_completed_stock_orders``
        names and writes its file, with ``option_orders_<Mon-DD-YYYY>.csv`` as the dated
        default name.

        The columns are ``chain_symbol``, ``expiration_date``, ``strike_price``, ``option_type``,
        ``side``, ``order_created_at``, ``direction``, ``order_quantity``, ``order_type``,
        ``opening_strategy``, ``closing_strategy``, ``price``, ``processed_quantity`` and
        ``account_number``. Account by account, in the order given, and each account's orders in
        history order, each order that is ``filled``, or that has fills and can no longer be
        cancelled whatever its ``state`` (no ``cancel_url`` and a ``processed_quantity`` above 0,
        such as an order cancelled after part of it filled), gets one row per leg, in leg order: the
        leg's own expiry, strike, type and side, and the order's other values, its
        ``processed_quantity`` among them. No other order is written. Each cell but the last is the
        value as Robinhood sent it; a field it left out or sent as ``null`` is an empty cell. The
        last cell, ``account_number``, is the order's ``account_number``, as the account listing
        spells it, whatever letter case the order uses. It is never empty: an order it writes that
        names no account raises before the file is written.

        Every order is read before the file is written: when a read fails, the call
        raises, no file is written, and a file already at the path is left untouched.
        Otherwise that file is replaced whole and keeps its mode: a write that fails leaves it
        as it was.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.
            account_number: The account or accounts to export; ``None`` exports the default
                account.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument has the wrong type, such as an ``account_number`` that is a set
                or a generator.
            ValueError: An argument's value is invalid, such as an empty ``account_number``
                sequence, an empty ``dir_path``, or a ``file_name`` that
                ``export_completed_stock_orders`` refuses. Also raised, once the listing is read,
                for an account number that isn't one of the listed accounts; a sequence's entry is
                named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is created.
            OSError: Before any request, the path names a directory (``IsADirectoryError``), a
                FIFO or another file that isn't a regular file, or a file the user can't write; or
                the file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: An order the export may write, or the account listing, holds a
                value that can't be read, such as an order's ``state`` that isn't text or a
                default account with no number.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts,
                or an order it writes is of an account not asked for, or names none.
        """
        return self._run(
            option_export(self._state, dir_path, file_name=file_name, account_number=account_number)
        )

    @requires_login
    def export_completed_crypto_orders(
        self,
        dir_path: str | os.PathLike[str],
        *,
        file_name: str | os.PathLike[str] | None = None,
    ) -> Path:
        """Write the completed crypto orders to a CSV under ``dir_path``.

        The file is named and written under ``dir_path`` as ``export_completed_stock_orders``
        names and writes its file, with ``crypto_orders_<Mon-DD-YYYY>.csv`` as the dated
        default name. The login's one crypto account is exported.

        The columns are ``symbol``, ``date``, ``order_type``, ``side``, ``fees``,
        ``quantity`` and ``average_price``. Each ``filled`` order with no ``cancel_url``,
        in history order, gets one row: ``symbol`` is its pair's asset code followed by
        its quote code (``BTCUSD``), ``date`` its ``last_transaction_at``, and ``fees``
        ``0.0`` when Robinhood sent no ``fees`` field or an empty list. No other order is
        written. Each other cell is the value as Robinhood sent it, written as Python's ``str``
        writes it; any other field Robinhood left out, and any field sent as ``null``, is an
        empty cell. Robinhood keeps the orders placed
        through the official Crypto Trading API (the ``crypto_api`` methods, such as
        ``order_crypto_api_limit``) in the same order history, so they are written by
        the same rule.

        The crypto account listing is read first, then every order and pair, all before the
        file is written: when a read fails, the call raises, no file is written, and a file
        already at the path is left untouched. Otherwise that file is replaced whole and keeps
        its mode: a write that fails leaves it as it was.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument has the wrong type.
            ValueError: An argument's value is invalid, such as an empty ``dir_path`` or a
                ``file_name`` that ``export_completed_stock_orders`` refuses.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is created.
            OSError: Before any request, the path names a directory (``IsADirectoryError``), a
                FIFO or another file that isn't a regular file, or a file the user can't write; or
                the file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
            UnreadableFieldError: An order the export may write, or a pair, holds a value that
                can't be read, such as an order's ``state`` that isn't text or a ``fees`` list that
                isn't empty.
            IncompleteResponseError: An order has no ``currency_pair_id``.
            UnknownCryptoPairError: No pair has an order's ``currency_pair_id``, or its
                pair lacks an asset or quote code.
        """
        return self._run(crypto_export(self._state, dir_path, file_name=file_name))


class AsyncMethods(AsyncCore):
    """The CSV export methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def export_completed_stock_orders(
        self,
        dir_path: str | os.PathLike[str],
        *,
        file_name: str | os.PathLike[str] | None = None,
        account_number: str | Sequence[str] | None = None,
    ) -> Path:
        """Write the completed stock orders to a CSV under ``dir_path``.

        The file is ``dir_path`` joined with the name: ``file_name`` with its last suffix
        replaced by ``.csv`` (``.csv`` added when it has none), or, when ``file_name`` is
        ``None`` or ``""``, ``stock_orders_<Mon-DD-YYYY>.csv`` from today's local date. A
        ``file_name`` may hold folders, which must exist, but can't leave ``dir_path``. A file
        already there is replaced whole and keeps its mode: a write that fails, on a full disk
        or by an interrupt say, leaves it as it was. The new file is written beside it and
        renamed over it, so the folder must accept a new file.

        The columns are ``symbol``, ``date``, ``order_type``, ``side``, ``fees``, ``quantity``,
        ``average_price`` and ``account_number``. Account by account, in the order given, and each
        account's orders in history order, a ``filled`` order with no ``cancel`` gets one row
        (``date`` is its ``last_transaction_at``), and a ``cancelled`` order gets one row per fill
        (the fill's ``timestamp``, ``quantity`` and ``price``; the order's ``fees`` on the first
        fill's row and ``0`` on each later one, so the column sums to the orders' fees); no other
        order is written. Each cell but those ``0`` fees and the last is the value as Robinhood sent
        it; a field it left out or sent as ``null`` is an empty cell. The last cell,
        ``account_number``, is the account the order's ``account`` URL names, as the account listing
        spells it, whatever letter case the order uses. It is never empty: an order it writes that
        names no account raises before the file is written.

        Every order and symbol is read before the file is written: when a read fails, the
        call raises, no file is written, and a file already at the path is left untouched.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.
            account_number: The account or accounts to export; ``None`` exports the default
                account.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument has the wrong type, such as an ``account_number`` that is a set
                or a generator.
            ValueError: An argument's value is invalid, such as an empty ``account_number``
                sequence, an empty ``dir_path``, or a ``file_name`` with a root, a drive or a ``..``
                part, or with no name to put ``.csv`` on: ``"."``, ``".."``, ``".csv"`` in any
                letter case, or one ending in a separator. Also raised, once the listing is read,
                for an account number that isn't one of the listed accounts; a sequence's entry is
                named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is created.
            OSError: Before any request, the path names a directory (``IsADirectoryError``), a
                FIFO or another file that isn't a regular file, or a file the user can't write; or
                the file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: An order the export may write, or the account listing, holds a
                value that can't be read, such as an order's ``state`` that isn't text or a
                default account with no number.
            IncompleteResponseError: A matched instrument has no ``symbol``, or an order
                to read by URL has no ``instrument``.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts,
                or an order it writes is of an account not asked for, or names none; or a batch of
                instruments doesn't match its ids one to one; or an order's ``instrument`` isn't a
                Robinhood instrument URL, raised before that URL is read, with the order as
                ``body``.
        """
        return await self._run(
            stock_export(self._state, dir_path, file_name=file_name, account_number=account_number)
        )

    @requires_login
    async def export_completed_option_orders(
        self,
        dir_path: str | os.PathLike[str],
        *,
        file_name: str | os.PathLike[str] | None = None,
        account_number: str | Sequence[str] | None = None,
    ) -> Path:
        """Write the completed option orders to a CSV under ``dir_path``.

        The file is named and written under ``dir_path`` as ``export_completed_stock_orders``
        names and writes its file, with ``option_orders_<Mon-DD-YYYY>.csv`` as the dated
        default name.

        The columns are ``chain_symbol``, ``expiration_date``, ``strike_price``, ``option_type``,
        ``side``, ``order_created_at``, ``direction``, ``order_quantity``, ``order_type``,
        ``opening_strategy``, ``closing_strategy``, ``price``, ``processed_quantity`` and
        ``account_number``. Account by account, in the order given, and each account's orders in
        history order, each order that is ``filled``, or that has fills and can no longer be
        cancelled whatever its ``state`` (no ``cancel_url`` and a ``processed_quantity`` above 0,
        such as an order cancelled after part of it filled), gets one row per leg, in leg order: the
        leg's own expiry, strike, type and side, and the order's other values, its
        ``processed_quantity`` among them. No other order is written. Each cell but the last is the
        value as Robinhood sent it; a field it left out or sent as ``null`` is an empty cell. The
        last cell, ``account_number``, is the order's ``account_number``, as the account listing
        spells it, whatever letter case the order uses. It is never empty: an order it writes that
        names no account raises before the file is written.

        Every order is read before the file is written: when a read fails, the call
        raises, no file is written, and a file already at the path is left untouched.
        Otherwise that file is replaced whole and keeps its mode: a write that fails leaves it
        as it was.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.
            account_number: The account or accounts to export; ``None`` exports the default
                account.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument has the wrong type, such as an ``account_number`` that is a set
                or a generator.
            ValueError: An argument's value is invalid, such as an empty ``account_number``
                sequence, an empty ``dir_path``, or a ``file_name`` that
                ``export_completed_stock_orders`` refuses. Also raised, once the listing is read,
                for an account number that isn't one of the listed accounts; a sequence's entry is
                named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is created.
            OSError: Before any request, the path names a directory (``IsADirectoryError``), a
                FIFO or another file that isn't a regular file, or a file the user can't write; or
                the file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnreadableFieldError: An order the export may write, or the account listing, holds a
                value that can't be read, such as an order's ``state`` that isn't text or a
                default account with no number.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts,
                or an order it writes is of an account not asked for, or names none.
        """
        return await self._run(
            option_export(self._state, dir_path, file_name=file_name, account_number=account_number)
        )

    @requires_login
    async def export_completed_crypto_orders(
        self,
        dir_path: str | os.PathLike[str],
        *,
        file_name: str | os.PathLike[str] | None = None,
    ) -> Path:
        """Write the completed crypto orders to a CSV under ``dir_path``.

        The file is named and written under ``dir_path`` as ``export_completed_stock_orders``
        names and writes its file, with ``crypto_orders_<Mon-DD-YYYY>.csv`` as the dated
        default name. The login's one crypto account is exported.

        The columns are ``symbol``, ``date``, ``order_type``, ``side``, ``fees``,
        ``quantity`` and ``average_price``. Each ``filled`` order with no ``cancel_url``,
        in history order, gets one row: ``symbol`` is its pair's asset code followed by
        its quote code (``BTCUSD``), ``date`` its ``last_transaction_at``, and ``fees``
        ``0.0`` when Robinhood sent no ``fees`` field or an empty list. No other order is
        written. Each other cell is the value as Robinhood sent it, written as Python's ``str``
        writes it; any other field Robinhood left out, and any field sent as ``null``, is an
        empty cell. Robinhood keeps the orders placed
        through the official Crypto Trading API (the ``crypto_api`` methods, such as
        ``order_crypto_api_limit``) in the same order history, so they are written by
        the same rule.

        The crypto account listing is read first, then every order and pair, all before the
        file is written: when a read fails, the call raises, no file is written, and a file
        already at the path is left untouched. Otherwise that file is replaced whole and keeps
        its mode: a write that fails leaves it as it was.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument has the wrong type.
            ValueError: An argument's value is invalid, such as an empty ``dir_path`` or a
                ``file_name`` that ``export_completed_stock_orders`` refuses.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is created.
            OSError: Before any request, the path names a directory (``IsADirectoryError``), a
                FIFO or another file that isn't a regular file, or a file the user can't write; or
                the file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts.
            MultipleProductAccountsError: Robinhood lists several crypto accounts for the login.
            UnreadableFieldError: An order the export may write, or a pair, holds a value that
                can't be read, such as an order's ``state`` that isn't text or a ``fees`` list that
                isn't empty.
            IncompleteResponseError: An order has no ``currency_pair_id``.
            UnknownCryptoPairError: No pair has an order's ``currency_pair_id``, or its
                pair lacks an asset or quote code.
        """
        return await self._run(crypto_export(self._state, dir_path, file_name=file_name))


def construct(state: ClientState) -> None:
    """Set up this slot's part of a new client; its constructor calls this once.

    Args:
        state: The new client's state.
    """
