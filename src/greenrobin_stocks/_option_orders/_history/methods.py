"""The option order history and cancel methods of ``Client`` and ``AsyncClient``, each guarded.

Each method runs one routine. The two mixins hold the same methods with the same docstrings,
and nothing else, so the clients' member check finds no helper to clash with.
"""

import datetime

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._option_orders._history.cancels import (
    cancel_one_option_order,
    cancel_open_option_orders,
    list_open_option_orders,
)
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._option_orders._history.vocabulary import (
    list_option_orders,
    read_option_order,
)


class SyncMethods(SyncCore):
    """The option order history and cancel methods on ``Client``."""

    @requires_login
    def get_all_option_orders(
        self, *, account_number: str | None = None, start_date: str | datetime.date | None = None
    ) -> list[OptionOrder]:
        """Read the option order history, every page of it.

        With no ``account_number``, the history covers every account of the login; with
        one, only that account's orders. Each leg carries its contract's expiry, strike and
        type; no option instrument is read.

        Args:
            account_number: Only this account's orders.
            start_date: Only the orders updated at or after it. A ``datetime`` with a time
                zone is sent in UTC, written ``YYYY-MM-DDTHH:MM:SSZ``; a ``datetime.date``
                means midnight UTC that day; a ``str`` is sent as given, surrounding
                whitespace removed, such as ``"2026-01-02"``.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``, or ``start_date`` is a
                ``datetime`` without a time zone, whose moment depends on the zone it is read
                in, or isn't a ``datetime``, ``datetime.date`` or ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits, or ``start_date``
                is an empty or blank string, or a ``datetime`` outside the years 1 to 9999 in
                UTC; nothing is sent.
            RequestFailedError: A page's request failed; no partial list is returned. Its
                kind, such as ``RequestRefusedError`` for an error status,
                ``RequestTimeoutError``, ``ConnectionFailedError`` or
                ``UnexpectedResponseError`` for a page that can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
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
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
            RequestFailedError: The request failed, a 404 for an unknown order included.
                Its kind, such as ``RequestRefusedError`` for an error status, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_option_order(self._state, order_id))

    @requires_login
    def get_all_open_option_orders(self, *, account_number: str | None = None) -> list[OptionOrder]:
        """Read the open option orders: those Robinhood still lets the caller cancel.

        Only the orders updated since 365 days and 12 hours before the call are read, so
        the read stays short as the history grows. Robinhood's "Placing an options trade"
        support article
        (https://robinhood.com/us/en/support/articles/placing-an-options-trade/) says, as of
        November 2026, that a good-til-canceled option order stays open for 90 days. The window
        is longer because the errors are unequal: a window too short can leave a resting order
        unlisted, while one too long only costs pages of history. An open order last updated
        before the window is not returned; ``cancel_all_option_orders`` reads the whole history,
        so it cancels such an order too. With no ``account_number``, every account's open orders
        are read; with one, only that account's.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, in Robinhood's order: every order except one whose ``cancel_url``
            is absent, ``null`` or empty. ``[]`` when none is open.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
            RequestFailedError: A page's request failed; no partial list is returned. Its
                kind, such as ``RequestRefusedError`` for an error status,
                ``RequestTimeoutError``, ``ConnectionFailedError`` or
                ``UnexpectedResponseError`` for a page that can't be read, says how.
            UnreadableFieldError: An open order holds a value a field can't read. Only the
                open orders are read into models, so a closed order's record stops nothing.
        """
        return self._run(list_open_option_orders(self._state, account_number=account_number))

    @requires_login
    def cancel_option_order(self, order_id: str) -> OptionOrder | None:
        """Cancel one option order with one POST, resent only after a 401.

        Args:
            order_id: The order's id, such as an ``OptionOrder``'s ``id``.

        Returns:
            ``None`` when Robinhood's answer is empty, else the order it sends back.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
            RequestFailedError: The cancel failed. Its kind, such as ``RequestRefusedError``
                when Robinhood refused it, with its status and body, or
                ``RequestTimeoutError``, says how. Only a 401 resends the POST, once, after the
                session is renewed. A success reply that can't be read as an order, or is a
                non-empty object with no order id, raises ``UnexpectedResponseError`` with the
                status and the reply as ``body``. In that case, or after a timeout, a dropped
                connection or a 5xx once the POST was sent, the cancel may have been accepted,
                so re-read the order rather than cancel it again.
        """
        return self._run(cancel_one_option_order(self._state, order_id))

    @requires_login
    def cancel_all_option_orders(self, *, account_number: str | None = None) -> list[OptionOrder]:
        """Cancel every open option order, by each order's id, in the order read.

        It reads the whole order history, not only the window ``get_all_open_option_orders``
        reads, so it also cancels an open order last updated before that window. With no
        ``account_number``, every account's open orders are cancelled; with one, only that
        account's. Before the first cancel, given an ``account_number``, every open order it
        can read must name that account: an order in another account, or naming none,
        cancels nothing. An open order with no id, or whose record can't be read, can't be
        cancelled by id: the others are still cancelled, then ``CancelAllError`` counts it in
        ``uncancelled``, naming no id; cancel those orders in the Robinhood app. Each cancel is
        one POST, resent only after a 401, never after a timeout, and its reply is read as
        ``cancel_option_order`` reads it. A failed cancel doesn't stop the rest: every open
        order with an id is tried, then ``CancelAllError`` names the ids cancelled and the ids
        that failed, such as an order that filled between the read and its cancel. A cancel
        whose success reply can't be read as an order, or is a non-empty object with no order
        id, fails too, as ``UnexpectedResponseError``: Robinhood may have accepted it. Only a
        ``RequestFailedError`` counts as a failed cancel: any other exception, such as a failed
        session renewal before a cancel, stops the run at once and sends none of the rest. A
        note on it says the cancel it stopped may have been accepted and counts the orders
        cancelled, failed and not attempted, naming no id; a ``KeyboardInterrupt`` or a task
        cancellation carries no such note. The orders cancelled stay cancelled; re-read the
        open orders (``get_all_open_option_orders``) to see what is left.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, as read before cancelling, when every cancel succeeded; ``[]``
            when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
            UnexpectedResponseError: Given an ``account_number``, an open order's
                ``account_number`` isn't that one: Robinhood didn't keep to the account asked
                for. No cancel is sent; ``body`` holds the order, and the message names no
                account.
            CancelAllError: At least one cancel failed, or an open order had no id or a
                record that can't be read, after every other cancel was sent. The first
                failed cancel is its ``__cause__``, or with none, an
                ``UnexpectedResponseError`` for the history read; ``uncancelled`` counts
                the orders with no cancel sent.
            RequestFailedError: The history read failed; no cancel is sent. Its kind, such
                as ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a page that
                can't be read, says how.
        """
        return self._run(cancel_open_option_orders(self._state, account_number=account_number))


class AsyncMethods(AsyncCore):
    """The option order history and cancel methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_option_orders(
        self, *, account_number: str | None = None, start_date: str | datetime.date | None = None
    ) -> list[OptionOrder]:
        """Read the option order history, every page of it.

        With no ``account_number``, the history covers every account of the login; with
        one, only that account's orders. Each leg carries its contract's expiry, strike and
        type; no option instrument is read.

        Args:
            account_number: Only this account's orders.
            start_date: Only the orders updated at or after it. A ``datetime`` with a time
                zone is sent in UTC, written ``YYYY-MM-DDTHH:MM:SSZ``; a ``datetime.date``
                means midnight UTC that day; a ``str`` is sent as given, surrounding
                whitespace removed, such as ``"2026-01-02"``.

        Returns:
            Every order, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``, or ``start_date`` is a
                ``datetime`` without a time zone, whose moment depends on the zone it is read
                in, or isn't a ``datetime``, ``datetime.date`` or ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits, or ``start_date``
                is an empty or blank string, or a ``datetime`` outside the years 1 to 9999 in
                UTC; nothing is sent.
            RequestFailedError: A page's request failed; no partial list is returned. Its
                kind, such as ``RequestRefusedError`` for an error status,
                ``RequestTimeoutError``, ``ConnectionFailedError`` or
                ``UnexpectedResponseError`` for a page that can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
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
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
            RequestFailedError: The request failed, a 404 for an unknown order included.
                Its kind, such as ``RequestRefusedError`` for an error status, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_option_order(self._state, order_id))

    @requires_login
    async def get_all_open_option_orders(
        self, *, account_number: str | None = None
    ) -> list[OptionOrder]:
        """Read the open option orders: those Robinhood still lets the caller cancel.

        Only the orders updated since 365 days and 12 hours before the call are read, so
        the read stays short as the history grows. Robinhood's "Placing an options trade"
        support article
        (https://robinhood.com/us/en/support/articles/placing-an-options-trade/) says, as of
        November 2026, that a good-til-canceled option order stays open for 90 days. The window
        is longer because the errors are unequal: a window too short can leave a resting order
        unlisted, while one too long only costs pages of history. An open order last updated
        before the window is not returned; ``cancel_all_option_orders`` reads the whole history,
        so it cancels such an order too. With no ``account_number``, every account's open orders
        are read; with one, only that account's.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, in Robinhood's order: every order except one whose ``cancel_url``
            is absent, ``null`` or empty. ``[]`` when none is open.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
            RequestFailedError: A page's request failed; no partial list is returned. Its
                kind, such as ``RequestRefusedError`` for an error status,
                ``RequestTimeoutError``, ``ConnectionFailedError`` or
                ``UnexpectedResponseError`` for a page that can't be read, says how.
            UnreadableFieldError: An open order holds a value a field can't read. Only the
                open orders are read into models, so a closed order's record stops nothing.
        """
        return await self._run(list_open_option_orders(self._state, account_number=account_number))

    @requires_login
    async def cancel_option_order(self, order_id: str) -> OptionOrder | None:
        """Cancel one option order with one POST, resent only after a 401.

        Args:
            order_id: The order's id, such as an ``OptionOrder``'s ``id``.

        Returns:
            ``None`` when Robinhood's answer is empty, else the order it sends back.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
            RequestFailedError: The cancel failed. Its kind, such as ``RequestRefusedError``
                when Robinhood refused it, with its status and body, or
                ``RequestTimeoutError``, says how. Only a 401 resends the POST, once, after the
                session is renewed. A success reply that can't be read as an order, or is a
                non-empty object with no order id, raises ``UnexpectedResponseError`` with the
                status and the reply as ``body``. In that case, or after a timeout, a dropped
                connection or a 5xx once the POST was sent, the cancel may have been accepted,
                so re-read the order rather than cancel it again.
        """
        return await self._run(cancel_one_option_order(self._state, order_id))

    @requires_login
    async def cancel_all_option_orders(
        self, *, account_number: str | None = None
    ) -> list[OptionOrder]:
        """Cancel every open option order, by each order's id, in the order read.

        It reads the whole order history, not only the window ``get_all_open_option_orders``
        reads, so it also cancels an open order last updated before that window. With no
        ``account_number``, every account's open orders are cancelled; with one, only that
        account's. Before the first cancel, given an ``account_number``, every open order it
        can read must name that account: an order in another account, or naming none,
        cancels nothing. An open order with no id, or whose record can't be read, can't be
        cancelled by id: the others are still cancelled, then ``CancelAllError`` counts it in
        ``uncancelled``, naming no id; cancel those orders in the Robinhood app. Each cancel is
        one POST, resent only after a 401, never after a timeout, and its reply is read as
        ``cancel_option_order`` reads it. A failed cancel doesn't stop the rest: every open
        order with an id is tried, then ``CancelAllError`` names the ids cancelled and the ids
        that failed, such as an order that filled between the read and its cancel. A cancel
        whose success reply can't be read as an order, or is a non-empty object with no order
        id, fails too, as ``UnexpectedResponseError``: Robinhood may have accepted it. Only a
        ``RequestFailedError`` counts as a failed cancel: any other exception, such as a failed
        session renewal before a cancel, stops the run at once and sends none of the rest. A
        note on it says the cancel it stopped may have been accepted and counts the orders
        cancelled, failed and not attempted, naming no id; a ``KeyboardInterrupt`` or a task
        cancellation carries no such note. The orders cancelled stay cancelled; re-read the
        open orders (``get_all_open_option_orders``) to see what is left.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, as read before cancelling, when every cancel succeeded; ``[]``
            when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
            UnexpectedResponseError: Given an ``account_number``, an open order's
                ``account_number`` isn't that one: Robinhood didn't keep to the account asked
                for. No cancel is sent; ``body`` holds the order, and the message names no
                account.
            CancelAllError: At least one cancel failed, or an open order had no id or a
                record that can't be read, after every other cancel was sent. The first
                failed cancel is its ``__cause__``, or with none, an
                ``UnexpectedResponseError`` for the history read; ``uncancelled`` counts
                the orders with no cancel sent.
            RequestFailedError: The history read failed; no cancel is sent. Its kind, such
                as ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a page that
                can't be read, says how.
        """
        return await self._run(
            cancel_open_option_orders(self._state, account_number=account_number)
        )
