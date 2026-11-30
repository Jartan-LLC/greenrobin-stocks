"""The stock open-order and cancel methods of ``Client`` and ``AsyncClient``, each guarded.

Each method runs one routine. Both mixins hold the same methods with the same
docstrings, and nothing else, so the clients' member check finds no helper to clash with.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._stock_orders._cancels.routines import (
    cancel_all,
    cancel_order,
    open_orders,
)
from greenrobin_stocks._stock_orders._history import StockOrder


class SyncMethods(SyncCore):
    """The stock open-order and cancel methods on ``Client``."""

    @requires_login
    def get_all_open_stock_orders(self, *, account_number: str | None = None) -> list[StockOrder]:
        """Read the stock orders still open: those Robinhood still lets you cancel.

        An order is open when it has a ``cancel`` URL. Only the orders updated in about the last
        365 days, counted in US Eastern Time, are read, so an older order that is still open is not
        returned. As of November 2026, Robinhood's glossary
        (https://robinhood.com/us/en/support/articles/360001215323/) gives stop-loss, stop-limit and
        trailing-stop orders no expiry, so an older order that is still open can be a
        good-til-canceled stop.
        ``cancel_all_stock_orders`` reads the whole history.

        With no ``account_number``, the open orders of every account are read; with one,
        only that account's.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits.
            RequestFailedError: A request failed.
            UnreadableFieldError: An open order holds a value a field can't read. A closed order is
                skipped unread.
        """
        return self._run(open_orders(self._state, account_number))

    @requires_login
    def cancel_stock_order(self, order_id: str) -> StockOrder | None:
        """Cancel one stock order with one POST, resent only after a 401.

        Args:
            order_id: The order's id, such as a ``StockOrder``'s ``id``.

        Returns:
            ``None`` when Robinhood answers with no body or ``{}``, as it does for an accepted
            cancel; the order as a ``StockOrder`` when it sends one back. Either means the
            cancel was accepted; ``get_stock_order_info`` reads the order's state after it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
            RequestFailedError: A request failed. A success reply that can't be read as an order,
                or is a non-empty object with no order id, raises ``UnexpectedResponseError`` with
                the reply as ``body``. In that case, or after a timeout, a dropped connection or a
                5xx once the POST was sent, the cancel may have been accepted, so re-read the order
                rather than cancel it again.
        """
        return self._run(cancel_order(self._state, order_id))

    @requires_login
    def cancel_all_stock_orders(self, *, account_number: str | None = None) -> list[StockOrder]:
        """Cancel every open stock order, one at a time, in the order read.

        An order is open when it has a ``cancel`` URL. Unlike ``get_all_open_stock_orders``, which
        reads only the orders updated in about the last 365 days, this reads the whole order
        history before the first cancel, so an old good-til-canceled stop that is still open is
        cancelled too.

        With no ``account_number``, the open orders of every account are cancelled; with one, only
        that account's, and if any open order it can read names another account or none, nothing
        is cancelled. An order the history lists more than once is cancelled once.

        Each order is cancelled as ``cancel_stock_order`` cancels it. A cancel that raises
        ``RequestFailedError`` doesn't stop the rest: one whose reply can't be read counts as
        failed, though Robinhood may have accepted it, and a cancel answered 429 or 503 fails as
        ``RetryLaterError``. After a session refresh answered 429 or 503, a later cancel that needs
        a refresh fails as ``RetryLaterError`` without sending it until the wait ends. An open order
        with no usable id, or whose record can't be read, is counted, not cancelled: cancel it in
        the Robinhood app.

        Any other exception, such as a session renewal that needs a full login, stops the run at
        once and sends none of the rest; an ``Exception`` carries a note counting the orders of
        each outcome. The orders cancelled stay cancelled, and the cancel it stopped during may
        have been accepted: call this again to cancel the rest, or read ``get_all_stock_orders`` for
        the orders that still have a ``cancel`` URL, though that read raises
        ``UnreadableFieldError`` if any order in the history can't be read.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, as read before cancelling, when every cancel succeeded and every
            open order could be named; ``[]`` when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
            UnexpectedResponseError: Given an ``account_number``, an open order isn't in that
                account; no cancel is sent, ``body`` holds the order, and the message names no
                account.
            CancelAllError: After every cancel was tried, at least one had failed or an open order
                couldn't be named. Its ``cancelled_ids``, ``failed_ids`` and ``uncancelled`` say
                which.
            RequestFailedError: A page's request failed; no cancel is sent.
        """
        return self._run(cancel_all(self._state, account_number))


class AsyncMethods(AsyncCore):
    """The stock open-order and cancel methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_open_stock_orders(
        self, *, account_number: str | None = None
    ) -> list[StockOrder]:
        """Read the stock orders still open: those Robinhood still lets you cancel.

        An order is open when it has a ``cancel`` URL. Only the orders updated in about the last
        365 days, counted in US Eastern Time, are read, so an older order that is still open is not
        returned. As of November 2026, Robinhood's glossary
        (https://robinhood.com/us/en/support/articles/360001215323/) gives stop-loss, stop-limit and
        trailing-stop orders no expiry, so an older order that is still open can be a
        good-til-canceled stop.
        ``cancel_all_stock_orders`` reads the whole history.

        With no ``account_number``, the open orders of every account are read; with one,
        only that account's.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``.
            ValueError: ``account_number`` isn't ASCII letters and digits.
            RequestFailedError: A request failed.
            UnreadableFieldError: An open order holds a value a field can't read. A closed order is
                skipped unread.
        """
        return await self._run(open_orders(self._state, account_number))

    @requires_login
    async def cancel_stock_order(self, order_id: str) -> StockOrder | None:
        """Cancel one stock order with one POST, resent only after a 401.

        Args:
            order_id: The order's id, such as a ``StockOrder``'s ``id``.

        Returns:
            ``None`` when Robinhood answers with no body or ``{}``, as it does for an accepted
            cancel; the order as a ``StockOrder`` when it sends one back. Either means the
            cancel was accepted; ``get_stock_order_info`` reads the order's state after it.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
            RequestFailedError: A request failed. A success reply that can't be read as an order,
                or is a non-empty object with no order id, raises ``UnexpectedResponseError`` with
                the reply as ``body``. In that case, or after a timeout, a dropped connection or a
                5xx once the POST was sent, the cancel may have been accepted, so re-read the order
                rather than cancel it again.
        """
        return await self._run(cancel_order(self._state, order_id))

    @requires_login
    async def cancel_all_stock_orders(
        self, *, account_number: str | None = None
    ) -> list[StockOrder]:
        """Cancel every open stock order, one at a time, in the order read.

        An order is open when it has a ``cancel`` URL. Unlike ``get_all_open_stock_orders``, which
        reads only the orders updated in about the last 365 days, this reads the whole order
        history before the first cancel, so an old good-til-canceled stop that is still open is
        cancelled too.

        With no ``account_number``, the open orders of every account are cancelled; with one, only
        that account's, and if any open order it can read names another account or none, nothing
        is cancelled. An order the history lists more than once is cancelled once.

        Each order is cancelled as ``cancel_stock_order`` cancels it. A cancel that raises
        ``RequestFailedError`` doesn't stop the rest: one whose reply can't be read counts as
        failed, though Robinhood may have accepted it, and a cancel answered 429 or 503 fails as
        ``RetryLaterError``. After a session refresh answered 429 or 503, a later cancel that needs
        a refresh fails as ``RetryLaterError`` without sending it until the wait ends. An open order
        with no usable id, or whose record can't be read, is counted, not cancelled: cancel it in
        the Robinhood app.

        Any other exception, such as a session renewal that needs a full login, stops the run at
        once and sends none of the rest; an ``Exception`` carries a note counting the orders of
        each outcome. The orders cancelled stay cancelled, and the cancel it stopped during may
        have been accepted: call this again to cancel the rest, or read ``get_all_stock_orders`` for
        the orders that still have a ``cancel`` URL, though that read raises
        ``UnreadableFieldError`` if any order in the history can't be read.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, as read before cancelling, when every cancel succeeded and every
            open order could be named; ``[]`` when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
            UnexpectedResponseError: Given an ``account_number``, an open order isn't in that
                account; no cancel is sent, ``body`` holds the order, and the message names no
                account.
            CancelAllError: After every cancel was tried, at least one had failed or an open order
                couldn't be named. Its ``cancelled_ids``, ``failed_ids`` and ``uncancelled`` say
                which.
            RequestFailedError: A page's request failed; no cancel is sent.
        """
        return await self._run(cancel_all(self._state, account_number))
