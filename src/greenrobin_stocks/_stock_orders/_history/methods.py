"""The stock order history methods of ``Client`` and ``AsyncClient``, each guarded.

Each method runs one routine. Both mixins hold the same methods with the same
docstrings, and nothing else, so the clients' member check finds no helper to clash with.
"""

import datetime

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._stock_orders._history.matching import find_orders
from greenrobin_stocks._stock_orders._history.models import StockOrder
from greenrobin_stocks._stock_orders._history.vocabulary import (
    list_stock_orders,
    read_stock_order,
)


class SyncMethods(SyncCore):
    """The stock order history methods on ``Client``."""

    @requires_login
    def get_all_stock_orders(
        self,
        *,
        account_number: str | None = None,
        start_date: str | datetime.date | None = None,
    ) -> list[StockOrder]:
        """Read the stock order history, every page of it.

        With no ``account_number``, the history covers every account of the login; with
        one, only that account's orders.

        Args:
            account_number: Only this account's orders.
            start_date: Only the orders updated at or after this point in time. A ``datetime``
                must have a time zone; a ``datetime.date`` means midnight UTC that day; a ``str``,
                such as ``"2026-01-02"``, is sent as given, surrounding whitespace removed.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or ``start_date`` is a ``datetime``
                with no time zone or isn't a ``datetime``, ``datetime.date`` or ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits, or ``start_date`` is an
                empty or blank string or a ``datetime`` outside the years 1 to 9999 once in UTC.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(
            list_stock_orders(self._state, account_number=account_number, start_date=start_date)
        )

    @requires_login
    def get_stock_order_info(self, order_id: str) -> StockOrder:
        """Read one stock order, with one request.

        Args:
            order_id: The order's id, such as a ``StockOrder``'s ``id``.

        Returns:
            The order.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``order_id`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``.
            RequestFailedError: A request failed.
            RequestRefusedError: No order has that id (a 404).
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_stock_order(self._state, order_id))

    @requires_login
    def find_stock_orders(
        self, *, account_number: str | None = None, **filters: object
    ) -> list[StockOrder]:
        """Read the stock orders that match every keyword given.

        With no ``account_number``, the orders of every account are read; with one, only
        that account's.

        Every other keyword is a ``StockOrder`` field name, matched when the order's field
        equals the value (``cancel=None`` keeps the orders with no cancel URL), or ``symbol``,
        matched when the order is for that stock's instrument. A number field, such as
        ``quantity``, is compared as a number, so ``quantity=1`` matches ``"1.00000000"``; a time
        field takes a ``datetime`` with a time zone. With no keyword but ``account_number``, every
        order read matches. A ``symbol`` costs one instrument request, sent before the history's
        pages.

        Args:
            account_number: Only this account's orders.
            **filters: The fields, or ``symbol``, with the value each must have.

        Returns:
            The matching orders, in Robinhood's order; ``[]`` when none matches.

        Raises:
            LoginRequiredError: The client isn't logged in.
            ValueError: Another keyword is neither a ``StockOrder`` field nor ``symbol``, such as
                one only in ``.raw``, the symbol is empty or holds a comma, or ``account_number``
                isn't ASCII letters and digits.
            TypeError: A number field's value is a ``float``, a ``bool`` or another type that
                can't be read exactly, another field's value is neither ``None`` nor of the field's
                type, a time field's ``datetime`` has no time zone, or ``symbol`` or
                ``account_number`` isn't a ``str``.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The symbol's instrument has no id.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(find_orders(self._state, filters, account_number))


class AsyncMethods(AsyncCore):
    """The stock order history methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_stock_orders(
        self,
        *,
        account_number: str | None = None,
        start_date: str | datetime.date | None = None,
    ) -> list[StockOrder]:
        """Read the stock order history, every page of it.

        With no ``account_number``, the history covers every account of the login; with
        one, only that account's orders.

        Args:
            account_number: Only this account's orders.
            start_date: Only the orders updated at or after this point in time. A ``datetime``
                must have a time zone; a ``datetime.date`` means midnight UTC that day; a ``str``,
                such as ``"2026-01-02"``, is sent as given, surrounding whitespace removed.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or ``start_date`` is a ``datetime``
                with no time zone or isn't a ``datetime``, ``datetime.date`` or ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits, or ``start_date`` is an
                empty or blank string or a ``datetime`` outside the years 1 to 9999 once in UTC.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(
            list_stock_orders(self._state, account_number=account_number, start_date=start_date)
        )

    @requires_login
    async def get_stock_order_info(self, order_id: str) -> StockOrder:
        """Read one stock order, with one request.

        Args:
            order_id: The order's id, such as a ``StockOrder``'s ``id``.

        Returns:
            The order.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``order_id`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``.
            RequestFailedError: A request failed.
            RequestRefusedError: No order has that id (a 404).
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_stock_order(self._state, order_id))

    @requires_login
    async def find_stock_orders(
        self, *, account_number: str | None = None, **filters: object
    ) -> list[StockOrder]:
        """Read the stock orders that match every keyword given.

        With no ``account_number``, the orders of every account are read; with one, only
        that account's.

        Every other keyword is a ``StockOrder`` field name, matched when the order's field
        equals the value (``cancel=None`` keeps the orders with no cancel URL), or ``symbol``,
        matched when the order is for that stock's instrument. A number field, such as
        ``quantity``, is compared as a number, so ``quantity=1`` matches ``"1.00000000"``; a time
        field takes a ``datetime`` with a time zone. With no keyword but ``account_number``, every
        order read matches. A ``symbol`` costs one instrument request, sent before the history's
        pages.

        Args:
            account_number: Only this account's orders.
            **filters: The fields, or ``symbol``, with the value each must have.

        Returns:
            The matching orders, in Robinhood's order; ``[]`` when none matches.

        Raises:
            LoginRequiredError: The client isn't logged in.
            ValueError: Another keyword is neither a ``StockOrder`` field nor ``symbol``, such as
                one only in ``.raw``, the symbol is empty or holds a comma, or ``account_number``
                isn't ASCII letters and digits.
            TypeError: A number field's value is a ``float``, a ``bool`` or another type that
                can't be read exactly, another field's value is neither ``None`` nor of the field's
                type, a time field's ``datetime`` has no time zone, or ``symbol`` or
                ``account_number`` isn't a ``str``.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The symbol's instrument has no id.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(find_orders(self._state, filters, account_number))
