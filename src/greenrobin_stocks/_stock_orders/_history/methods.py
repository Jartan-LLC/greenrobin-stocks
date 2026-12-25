"""The stock order history methods of ``Client`` and ``AsyncClient``.

The mixins hold nothing else, so the clients' member check finds no helper to clash with.
"""

import datetime
from collections.abc import Sequence
from typing import Unpack

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._stock_orders._history.matching import StockOrderFilters, find_orders
from greenrobin_stocks._stock_orders._history.models import StockOrder
from greenrobin_stocks._stock_orders._history.vocabulary import (
    read_stock_order,
    read_stock_orders,
)


class SyncMethods(SyncCore):
    """The stock order history methods on ``Client``."""

    @requires_login
    def get_all_stock_orders(
        self,
        *,
        account_number: str | Sequence[str] | None = None,
        start_date: str | datetime.date | None = None,
    ) -> list[StockOrder]:
        """Read the stock order history, every page of it.

        The account listing is read first, to find the default account or to match each number
        given; up to 12 accounts are read with one request.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.
            start_date: Only the orders updated at or after this point in time. A ``datetime``
                needs a time zone; a ``datetime.date`` means midnight UTC that day; a ``str``,
                such as ``"2026-01-02"``, is sent with surrounding whitespace removed.

        Returns:
            Every order, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number`` or a
                ``datetime`` with no time zone.
            ValueError: An argument's value is invalid, such as an account number that isn't one
                of the listed accounts, or a blank ``start_date``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing or an order.
        """
        return self._run(
            read_stock_orders(self._state, account_number=account_number, start_date=start_date)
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
            UnexpectedResponseError: Robinhood answered with an object that has no order id.
            UnreadableFieldError: Robinhood's answer isn't a JSON object, such as an empty body,
                or holds a value a field can't read.
        """
        return self._run(read_stock_order(self._state, order_id))

    @requires_login
    def find_stock_orders(
        self,
        *,
        account_number: str | Sequence[str] | None = None,
        **filters: Unpack[StockOrderFilters],
    ) -> list[StockOrder]:
        """Read the stock orders that match every keyword given.

        Each keyword but ``account_number`` and ``symbol`` is a ``StockOrder`` field, matched
        when the order's field equals the value, ``None`` matching an order where the field is
        absent (``cancel=None`` keeps the orders with no cancel URL). ``symbol`` matches the
        orders for that stock's instrument. A key that takes a ``Decimal`` is compared as a
        number, so ``quantity=1`` matches ``"1.00000000"``. With no keyword but
        ``account_number``, every order read matches. The orders are read as
        ``get_all_stock_orders`` reads them; a ``symbol`` costs one more request.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.
            **filters: The keywords to match on, each optional; ``StockOrderFilters`` lists them
                and the values each takes.

        Returns:
            The matching orders, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when none matches.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``, a
                ``float`` or a ``bool`` for a key that takes a ``Decimal``, or a ``datetime``
                with no time zone.
            ValueError: An argument's value is invalid, such as a keyword that isn't a
                ``StockOrder`` field or ``symbol`` (a key only in ``.raw`` included), or an
                account number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The symbol's instrument has no id; its ``subject`` is the
                symbol, trimmed and upper-cased.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; the instrument lookup's answer is malformed or holds several instruments;
                or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                instrument, the account listing or an order.
        """
        return self._run(find_orders(self._state, filters, account_number))


class AsyncMethods(AsyncCore):
    """The stock order history methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_stock_orders(
        self,
        *,
        account_number: str | Sequence[str] | None = None,
        start_date: str | datetime.date | None = None,
    ) -> list[StockOrder]:
        """Read the stock order history, every page of it.

        The account listing is read first, to find the default account or to match each number
        given; up to 12 accounts are read with one request.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.
            start_date: Only the orders updated at or after this point in time. A ``datetime``
                needs a time zone; a ``datetime.date`` means midnight UTC that day; a ``str``,
                such as ``"2026-01-02"``, is sent with surrounding whitespace removed.

        Returns:
            Every order, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number`` or a
                ``datetime`` with no time zone.
            ValueError: An argument's value is invalid, such as an account number that isn't one
                of the listed accounts, or a blank ``start_date``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing or an order.
        """
        return await self._run(
            read_stock_orders(self._state, account_number=account_number, start_date=start_date)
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
            UnexpectedResponseError: Robinhood answered with an object that has no order id.
            UnreadableFieldError: Robinhood's answer isn't a JSON object, such as an empty body,
                or holds a value a field can't read.
        """
        return await self._run(read_stock_order(self._state, order_id))

    @requires_login
    async def find_stock_orders(
        self,
        *,
        account_number: str | Sequence[str] | None = None,
        **filters: Unpack[StockOrderFilters],
    ) -> list[StockOrder]:
        """Read the stock orders that match every keyword given.

        Each keyword but ``account_number`` and ``symbol`` is a ``StockOrder`` field, matched
        when the order's field equals the value, ``None`` matching an order where the field is
        absent (``cancel=None`` keeps the orders with no cancel URL). ``symbol`` matches the
        orders for that stock's instrument. A key that takes a ``Decimal`` is compared as a
        number, so ``quantity=1`` matches ``"1.00000000"``. With no keyword but
        ``account_number``, every order read matches. The orders are read as
        ``get_all_stock_orders`` reads them; a ``symbol`` costs one more request.

        Args:
            account_number: The account or accounts to read; ``None`` reads the default account.
            **filters: The keywords to match on, each optional; ``StockOrderFilters`` lists them
                and the values each takes.

        Returns:
            The matching orders, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when none matches.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument has the wrong type, such as a set for ``account_number``, a
                ``float`` or a ``bool`` for a key that takes a ``Decimal``, or a ``datetime``
                with no time zone.
            ValueError: An argument's value is invalid, such as a keyword that isn't a
                ``StockOrder`` field or ``symbol`` (a key only in ``.raw`` included), or an
                account number that isn't one of the listed accounts.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The symbol's instrument has no id; its ``subject`` is the
                symbol, trimmed and upper-cased.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; the instrument lookup's answer is malformed or holds several instruments;
                or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                instrument, the account listing or an order.
        """
        return await self._run(find_orders(self._state, filters, account_number))
