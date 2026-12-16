"""The stock order history methods of ``Client`` and ``AsyncClient``, each guarded.

Each method runs one routine. Both mixins hold the same methods with the same
docstrings, and nothing else, so the clients' member check finds no helper to clash with.
"""

import datetime
from collections.abc import Sequence

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._stock_orders._history.matching import find_orders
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

        The history covers the default account, or the account or accounts given. The account
        listing is read first, to find the default or to match each number given; up to 12
        accounts are read with one request.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.
            start_date: Only the orders updated at or after this point in time. A ``datetime``
                must have a time zone; a ``datetime.date`` means midnight UTC that day; a ``str``,
                such as ``"2026-01-02"``, is sent as given, surrounding whitespace removed.

        Returns:
            Every order, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``start_date`` is a ``datetime`` with no time
                zone or isn't a ``datetime``, ``datetime.date`` or ``str``.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``start_date`` is an empty or blank string or a ``datetime`` outside the
                years 1 to 9999 once in UTC.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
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
            UnreadableFieldError: Robinhood answered with a value a field can't read, or with a
                success answer that isn't a JSON object, such as an empty body.
        """
        return self._run(read_stock_order(self._state, order_id))

    @requires_login
    def find_stock_orders(
        self, *, account_number: str | Sequence[str] | None = None, **filters: object
    ) -> list[StockOrder]:
        """Read the stock orders that match every keyword given.

        The orders read are the default account's, or those of the account or accounts given.

        Every other keyword is a ``StockOrder`` field name, matched when the order's field
        equals the value (``cancel=None`` keeps the orders with no cancel URL), or ``symbol``,
        matched when the order is for that stock's instrument. A number field, such as
        ``quantity``, is compared as a number, so ``quantity=1`` matches ``"1.00000000"``; a time
        field takes a ``datetime`` with a time zone. With no keyword but ``account_number``, every
        order read matches. A ``symbol`` costs one instrument request, sent before the account
        listing and the history's pages.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.
            **filters: The fields, or ``symbol``, with the value each must have.

        Returns:
            The matching orders, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when another keyword is neither a ``StockOrder`` field nor ``symbol``, such as
                one only in ``.raw``, or the symbol is empty or holds a comma.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when a number field's value is a ``float``, a ``bool``
                or another type that can't be read exactly, another field's value is neither
                ``None`` nor of the field's type, a whole-number field's value is a ``bool``, a time
                field's ``datetime`` has no time zone, or ``symbol`` isn't a ``str``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The symbol's instrument has no id.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; the instrument lookup's answer has no ``results`` list, more than one
                instrument, or a result that isn't an object; or an order is of an account not
                asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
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

        The history covers the default account, or the account or accounts given. The account
        listing is read first, to find the default or to match each number given; up to 12
        accounts are read with one request.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.
            start_date: Only the orders updated at or after this point in time. A ``datetime``
                must have a time zone; a ``datetime.date`` means midnight UTC that day; a ``str``,
                such as ``"2026-01-02"``, is sent as given, surrounding whitespace removed.

        Returns:
            Every order, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``start_date`` is a ``datetime`` with no time
                zone or isn't a ``datetime``, ``datetime.date`` or ``str``.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``start_date`` is an empty or blank string or a ``datetime`` outside the
                years 1 to 9999 once in UTC.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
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
            UnreadableFieldError: Robinhood answered with a value a field can't read, or with a
                success answer that isn't a JSON object, such as an empty body.
        """
        return await self._run(read_stock_order(self._state, order_id))

    @requires_login
    async def find_stock_orders(
        self, *, account_number: str | Sequence[str] | None = None, **filters: object
    ) -> list[StockOrder]:
        """Read the stock orders that match every keyword given.

        The orders read are the default account's, or those of the account or accounts given.

        Every other keyword is a ``StockOrder`` field name, matched when the order's field
        equals the value (``cancel=None`` keeps the orders with no cancel URL), or ``symbol``,
        matched when the order is for that stock's instrument. A number field, such as
        ``quantity``, is compared as a number, so ``quantity=1`` matches ``"1.00000000"``; a time
        field takes a ``datetime`` with a time zone. With no keyword but ``account_number``, every
        order read matches. A ``symbol`` costs one instrument request, sent before the account
        listing and the history's pages.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.
            **filters: The fields, or ``symbol``, with the value each must have.

        Returns:
            The matching orders, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when another keyword is neither a ``StockOrder`` field nor ``symbol``, such as
                one only in ``.raw``, or the symbol is empty or holds a comma.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when a number field's value is a ``float``, a ``bool``
                or another type that can't be read exactly, another field's value is neither
                ``None`` nor of the field's type, a whole-number field's value is a ``bool``, a time
                field's ``datetime`` has no time zone, or ``symbol`` isn't a ``str``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The symbol's instrument has no id.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; the instrument lookup's answer has no ``results`` list, more than one
                instrument, or a result that isn't an object; or an order is of an account not
                asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` that can't be read, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
        """
        return await self._run(find_orders(self._state, filters, account_number))
