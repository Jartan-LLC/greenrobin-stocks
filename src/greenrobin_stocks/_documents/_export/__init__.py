"""The CSV export: completed stock, option and crypto orders as CSV.

This sub-package holds the export methods of ``SyncMethods`` and ``AsyncMethods``,
each guarded and one line over a routine of ``routines.py``. ``files.py`` decides where the
CSV goes and holds the one callable that writes it; ``rows.py`` decides which orders are
written and their cells. It exports nothing.
"""

import os
from pathlib import Path

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._documents._export.routines import (
    crypto_export,
    option_export,
    stock_export,
)

__all__: list[str] = []


class SyncMethods(SyncCore):
    """The CSV export methods on ``Client``."""

    @requires_login
    def export_completed_stock_orders(
        self,
        dir_path: str | os.PathLike[str],
        *,
        file_name: str | os.PathLike[str] | None = None,
        account_number: str | None = None,
    ) -> Path:
        """Write the completed stock orders to a CSV under ``dir_path``.

        The file is ``dir_path`` joined with the name: ``file_name`` with its last suffix
        replaced by ``.csv`` (``.csv`` added when it has none), or, when ``file_name`` is
        ``None`` or ``""``, ``stock_orders_<Mon-DD-YYYY>.csv`` from today's local date. A
        ``file_name`` holding folders lands in those folders under ``dir_path``, and they must
        exist; one with a root, a drive or a ``..`` part is refused, so the file never lands
        outside ``dir_path``, and so is one with no name to put ``.csv`` on. A file already
        there is replaced, and a write that fails part-way, on a full disk say, leaves it
        partial.

        The columns are ``symbol``, ``date``, ``order_type``, ``side``, ``fees``,
        ``quantity`` and ``average_price``. In history order, a ``filled`` order with no
        ``cancel`` gets one row (``date`` is its ``last_transaction_at``), and a
        ``cancelled`` order gets one row per fill (the fill's ``timestamp``, ``quantity``
        and ``price``, the order's ``fees``); no other order is written. Each cell is the
        value as Robinhood sent it; a field it left out or sent as ``null`` is an empty
        cell. Symbols come from batched instrument reads, one request per 75 ids; an
        instrument they don't match, or an order with no instrument id, is read by its
        instrument URL.

        Every order and symbol is read before the file is opened: when a read fails, the
        call raises, no file is written, and a file already at the path is left untouched.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.
            account_number: Export only this account's orders; ``None`` exports every
                account's orders.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument of the wrong type; nothing is sent.
            ValueError: ``dir_path`` is empty, ``account_number`` is empty or holds
                anything but ASCII letters and digits, or ``file_name`` has a root, a drive
                or a ``..`` part, or no name to put ``.csv`` on: ``"."``, ``".csv"`` in any
                letter case, or one ending in a separator; nothing is sent.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is sent and nothing is created.
            OSError: The file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A read failed: its kind, such as ``RequestRefusedError``
                for an error status (an instrument URL answered 404 included), says how.
            UnreadableFieldError: An order's ``state`` or ``cancel`` isn't text, or a
                ``filled`` or ``cancelled`` order the export may write holds a value a
                field can't read. Only those orders are read into models, so another
                order stops nothing.
            IncompleteResponseError: A matched instrument has no ``symbol``, or an order
                to read by URL has no ``instrument``.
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
        account_number: str | None = None,
    ) -> Path:
        """Write the completed option orders to a CSV under ``dir_path``.

        The file is named and written under ``dir_path`` as ``export_completed_stock_orders``
        names and writes its file, with ``option_orders_<Mon-DD-YYYY>.csv`` as the dated
        default name.

        The columns are ``chain_symbol``, ``expiration_date``, ``strike_price``,
        ``option_type``, ``side``, ``order_created_at``, ``direction``,
        ``order_quantity``, ``order_type``, ``opening_strategy``, ``closing_strategy``,
        ``price`` and ``processed_quantity``. Each ``filled`` order, in history order,
        gets one row per leg, in leg order: the leg's own expiry, strike, type and side,
        and the order's other values. No other order is written, and no leg's option is
        read. Each cell is the value as Robinhood sent it; a field it left out or sent as
        ``null`` is an empty cell.

        Every order is read before the file is opened: when a read fails, the call
        raises, no file is written, and a file already at the path is left untouched.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.
            account_number: Export only this account's orders; ``None`` exports every
                account's orders.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument of the wrong type; nothing is sent.
            ValueError: ``dir_path`` is empty, ``account_number`` is empty or holds
                anything but ASCII letters and digits, or ``file_name`` has a root, a drive
                or a ``..`` part, or no name to put ``.csv`` on: ``"."``, ``".csv"`` in any
                letter case, or one ending in a separator; nothing is sent.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is sent and nothing is created.
            OSError: The file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A read failed: its kind, such as ``RequestRefusedError``
                for an error status, says how.
            UnreadableFieldError: An order's ``state`` isn't text, or a ``filled`` order
                holds a value a field can't read. Only the ``filled`` orders are read into
                models, so another order stops nothing.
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
        ``0.0`` when Robinhood sent no ``fees`` field. No other order is written. Each
        other cell is the value as Robinhood sent it; a field it left out or sent as
        ``null`` is an empty cell. The pairs are read once, and no quote is read.

        Every order and pair is read before the file is opened: when a read fails, the
        call raises, no file is written, and a file already at the path is left untouched.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument of the wrong type; nothing is sent.
            ValueError: ``dir_path`` is empty, or ``file_name`` has a root, a drive or a
                ``..`` part, or no name to put ``.csv`` on: ``"."``, ``".csv"`` in any letter
                case, or one ending in a separator; nothing is sent.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is sent and nothing is created.
            OSError: The file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A read failed: its kind, such as ``RequestRefusedError``
                for an error status, says how.
            UnreadableFieldError: An order's ``state`` or ``cancel_url`` isn't text, a
                pair's ``id`` isn't a hyphenated UUID, or an order written or its pair
                holds a value a field can't read. Only the orders written and their pairs
                are read into models, so another order or pair stops nothing.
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
        account_number: str | None = None,
    ) -> Path:
        """Write the completed stock orders to a CSV under ``dir_path``.

        The file is ``dir_path`` joined with the name: ``file_name`` with its last suffix
        replaced by ``.csv`` (``.csv`` added when it has none), or, when ``file_name`` is
        ``None`` or ``""``, ``stock_orders_<Mon-DD-YYYY>.csv`` from today's local date. A
        ``file_name`` holding folders lands in those folders under ``dir_path``, and they must
        exist; one with a root, a drive or a ``..`` part is refused, so the file never lands
        outside ``dir_path``, and so is one with no name to put ``.csv`` on. A file already
        there is replaced, and a write that fails part-way, on a full disk say, leaves it
        partial.

        The columns are ``symbol``, ``date``, ``order_type``, ``side``, ``fees``,
        ``quantity`` and ``average_price``. In history order, a ``filled`` order with no
        ``cancel`` gets one row (``date`` is its ``last_transaction_at``), and a
        ``cancelled`` order gets one row per fill (the fill's ``timestamp``, ``quantity``
        and ``price``, the order's ``fees``); no other order is written. Each cell is the
        value as Robinhood sent it; a field it left out or sent as ``null`` is an empty
        cell. Symbols come from batched instrument reads, one request per 75 ids; an
        instrument they don't match, or an order with no instrument id, is read by its
        instrument URL.

        Every order and symbol is read before the file is opened: when a read fails, the
        call raises, no file is written, and a file already at the path is left untouched.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.
            account_number: Export only this account's orders; ``None`` exports every
                account's orders.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument of the wrong type; nothing is sent.
            ValueError: ``dir_path`` is empty, ``account_number`` is empty or holds
                anything but ASCII letters and digits, or ``file_name`` has a root, a drive
                or a ``..`` part, or no name to put ``.csv`` on: ``"."``, ``".csv"`` in any
                letter case, or one ending in a separator; nothing is sent.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is sent and nothing is created.
            OSError: The file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A read failed: its kind, such as ``RequestRefusedError``
                for an error status (an instrument URL answered 404 included), says how.
            UnreadableFieldError: An order's ``state`` or ``cancel`` isn't text, or a
                ``filled`` or ``cancelled`` order the export may write holds a value a
                field can't read. Only those orders are read into models, so another
                order stops nothing.
            IncompleteResponseError: A matched instrument has no ``symbol``, or an order
                to read by URL has no ``instrument``.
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
        account_number: str | None = None,
    ) -> Path:
        """Write the completed option orders to a CSV under ``dir_path``.

        The file is named and written under ``dir_path`` as ``export_completed_stock_orders``
        names and writes its file, with ``option_orders_<Mon-DD-YYYY>.csv`` as the dated
        default name.

        The columns are ``chain_symbol``, ``expiration_date``, ``strike_price``,
        ``option_type``, ``side``, ``order_created_at``, ``direction``,
        ``order_quantity``, ``order_type``, ``opening_strategy``, ``closing_strategy``,
        ``price`` and ``processed_quantity``. Each ``filled`` order, in history order,
        gets one row per leg, in leg order: the leg's own expiry, strike, type and side,
        and the order's other values. No other order is written, and no leg's option is
        read. Each cell is the value as Robinhood sent it; a field it left out or sent as
        ``null`` is an empty cell.

        Every order is read before the file is opened: when a read fails, the call
        raises, no file is written, and a file already at the path is left untouched.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.
            account_number: Export only this account's orders; ``None`` exports every
                account's orders.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument of the wrong type; nothing is sent.
            ValueError: ``dir_path`` is empty, ``account_number`` is empty or holds
                anything but ASCII letters and digits, or ``file_name`` has a root, a drive
                or a ``..`` part, or no name to put ``.csv`` on: ``"."``, ``".csv"`` in any
                letter case, or one ending in a separator; nothing is sent.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is sent and nothing is created.
            OSError: The file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A read failed: its kind, such as ``RequestRefusedError``
                for an error status, says how.
            UnreadableFieldError: An order's ``state`` isn't text, or a ``filled`` order
                holds a value a field can't read. Only the ``filled`` orders are read into
                models, so another order stops nothing.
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
        ``0.0`` when Robinhood sent no ``fees`` field. No other order is written. Each
        other cell is the value as Robinhood sent it; a field it left out or sent as
        ``null`` is an empty cell. The pairs are read once, and no quote is read.

        Every order and pair is read before the file is opened: when a read fails, the
        call raises, no file is written, and a file already at the path is left untouched.

        Args:
            dir_path: The directory to write in, which must exist.
            file_name: The file's name; ``None`` for the dated default.

        Returns:
            The absolute path of the CSV written.

        Raises:
            TypeError: An argument of the wrong type; nothing is sent.
            ValueError: ``dir_path`` is empty, or ``file_name`` has a root, a drive or a
                ``..`` part, or no name to put ``.csv`` on: ``"."``, ``".csv"`` in any letter
                case, or one ending in a separator; nothing is sent.
            FileNotFoundError: ``dir_path``, or a folder ``file_name`` holds, doesn't exist
                or isn't a directory; nothing is sent and nothing is created.
            OSError: The file couldn't be written.
            UnicodeEncodeError: A value Robinhood sent can't be written as UTF-8; no file
                is written, and one already at the path is left untouched.
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A read failed: its kind, such as ``RequestRefusedError``
                for an error status, says how.
            UnreadableFieldError: An order's ``state`` or ``cancel_url`` isn't text, a
                pair's ``id`` isn't a hyphenated UUID, or an order written or its pair
                holds a value a field can't read. Only the orders written and their pairs
                are read into models, so another order or pair stops nothing.
            IncompleteResponseError: An order has no ``currency_pair_id``.
            UnknownCryptoPairError: No pair has an order's ``currency_pair_id``, or its
                pair lacks an asset or quote code.
        """
        return await self._run(crypto_export(self._state, dir_path, file_name=file_name))
