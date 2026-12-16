"""The option order history methods of ``Client`` and ``AsyncClient``, each guarded.

Each method runs one routine. The two mixins hold the same methods with the same docstrings,
and nothing else, so the clients' member check finds no helper to clash with.
"""

import datetime
from collections.abc import Sequence

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._option_orders._history.vocabulary import (
    list_option_orders,
    read_option_order,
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

        Without ``account_number``, the default account's orders are read; given one number or
        several, only those accounts'. Each account's history is read on its own, every page
        of it, after one read of the account listing.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.
            start_date: Only the orders updated at or after it. A ``datetime`` must have a time
                zone; a ``datetime.date`` means midnight UTC that day; a ``str``, such as
                ``"2026-01-02"``, is sent as given, surrounding whitespace removed.

        Returns:
            Every order, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. A ``start_date`` that is a ``datetime`` without a time
                zone, or isn't a ``datetime``, ``datetime.date`` or ``str``, raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                A ``start_date`` that is an empty or blank string, or a ``datetime`` outside the
                years 1 to 9999 in UTC, raises it too.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                that can't be read, or, given ``account_number``, has an ``account_number`` that
                isn't a string; or, without ``account_number``, the default account has no number
                or one that isn't ASCII letters and digits.
        """
        return self._run(
            list_option_orders(self._state, account_number=account_number, start_date=start_date)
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
            UnreadableFieldError: Robinhood answered with a value a field can't read, or with a
                success answer that isn't a JSON object, such as an empty body.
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

        Without ``account_number``, the default account's orders are read; given one number or
        several, only those accounts'. Each account's history is read on its own, every page
        of it, after one read of the account listing.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.
            start_date: Only the orders updated at or after it. A ``datetime`` must have a time
                zone; a ``datetime.date`` means midnight UTC that day; a ``str``, such as
                ``"2026-01-02"``, is sent as given, surrounding whitespace removed.

        Returns:
            Every order, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. A ``start_date`` that is a ``datetime`` without a time
                zone, or isn't a ``datetime``, ``datetime.date`` or ``str``, raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                A ``start_date`` that is an empty or blank string, or a ``datetime`` outside the
                years 1 to 9999 in UTC, raises it too.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts, or an order is of an account not asked for, or names none.
            UnreadableFieldError: Robinhood answered with a value a field can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                that can't be read, or, given ``account_number``, has an ``account_number`` that
                isn't a string; or, without ``account_number``, the default account has no number
                or one that isn't ASCII letters and digits.
        """
        return await self._run(
            list_option_orders(self._state, account_number=account_number, start_date=start_date)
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
            UnreadableFieldError: Robinhood answered with a value a field can't read, or with a
                success answer that isn't a JSON object, such as an empty body.
        """
        return await self._run(read_option_order(self._state, order_id))
