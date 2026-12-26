"""The option order history methods of ``Client`` and ``AsyncClient``.

The mixins hold nothing else, so the clients' member check finds no helper to clash with.
"""

import datetime
from collections.abc import Sequence

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._option_orders._history.vocabulary import (
    read_option_order,
    read_option_orders,
)


class SyncMethods(SyncCore):
    """The option order history methods on ``Client``."""

    @requires_login
    def get_all_option_orders(
        self,
        *,
        account_number: str | Sequence[str] | None = None,
        start_date: str | datetime.date | None = None,
    ) -> list[OptionOrder]:
        """Read the default account's option orders, or those of the account or accounts given.

        The account listing is read first, to find the default account or to match each number
        given; then each account's history is read, every page of it, with requests of its own.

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
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts, or a blank ``start_date``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing or an order.
        """
        return self._run(
            read_option_orders(self._state, account_number=account_number, start_date=start_date)
        )

    @requires_login
    def get_option_order_info(self, order_id: str) -> OptionOrder:
        """Read one option order, with one request.

        Args:
            order_id: The order's id, such as an ``OptionOrder``'s ``id``.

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
        return self._run(read_option_order(self._state, order_id))


class AsyncMethods(AsyncCore):
    """The option order history methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_option_orders(
        self,
        *,
        account_number: str | Sequence[str] | None = None,
        start_date: str | datetime.date | None = None,
    ) -> list[OptionOrder]:
        """Read the default account's option orders, or those of the account or accounts given.

        The account listing is read first, to find the default account or to match each number
        given; then each account's history is read, every page of it, with requests of its own.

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
            ValueError: An argument's value is invalid, such as an empty sequence or an account
                number that isn't one of the listed accounts, or a blank ``start_date``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read, in the
                account listing or an order.
        """
        return await self._run(
            read_option_orders(self._state, account_number=account_number, start_date=start_date)
        )

    @requires_login
    async def get_option_order_info(self, order_id: str) -> OptionOrder:
        """Read one option order, with one request.

        Args:
            order_id: The order's id, such as an ``OptionOrder``'s ``id``.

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
        return await self._run(read_option_order(self._state, order_id))
