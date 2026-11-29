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
        365 days, counted in US Eastern Time, are read: the read starts 365 days and 12 hours
        before the call, so a daylight-saving change can't shorten the window. An open order
        last updated more than about 365 days ago is not returned. As of 2026-11, Robinhood's
        glossary (https://robinhood.com/us/en/support/articles/360001215323/) gives a 90-day
        expiry for good-til-canceled limit orders, and none for stop-loss, stop-limit or
        trailing-stop orders, so an open order last updated more than about 365 days ago can be
        a good-til-canceled stop.
        ``cancel_all_stock_orders`` reads without this bound.

        With no ``account_number``, the open orders of every account are read; with one,
        only that account's.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
            RequestFailedError: A page's request failed; no partial list is returned. Its
                kind, such as ``RequestRefusedError`` for an error status, says how.
            UnreadableFieldError: An open order holds a value a field can't read. A closed
                order is never read into a model, so one with such a value is left out.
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
            RequestFailedError: The cancel failed: a refusal or a server error as
                ``RequestRefusedError`` with Robinhood's status and body (a 429 or 503 as
                ``RetryLaterError``), a timeout as ``RequestTimeoutError``. Only a 401 resends the
                POST, once, after the session is renewed. A success reply that can't be read as
                an order, or is a non-empty object with no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``. In that
                case, or after a timeout, a dropped connection or a 5xx once the POST was sent,
                the cancel may have been accepted, so re-read the order rather than cancel it
                again.
        """
        return self._run(cancel_order(self._state, order_id))

    @requires_login
    def cancel_all_stock_orders(self, *, account_number: str | None = None) -> list[StockOrder]:
        """Cancel every open stock order, one at a time, in the order read.

        The open orders are those Robinhood still lets you cancel: an order is open when it has
        a ``cancel`` URL. Unlike ``get_all_open_stock_orders``, which reads only the orders
        updated in about the last 365 days, this reads the whole order history, every page of
        it, so an open order last updated more than 365 days ago is cancelled too. As of 2026-11,
        Robinhood's glossary (https://robinhood.com/us/en/support/articles/360001215323/) gives
        no expiry for good-til-canceled stop-loss, stop-limit or trailing-stop orders, so such an
        order can still be open.

        With no ``account_number``, the open orders of every account are cancelled; with one, only
        that account's. An open order with no id, an id that is empty or holds a character other
        than an ASCII letter, a digit or ``-``, or a record that can't be read, can't be named in a
        cancel: it is counted, not cancelled, and the rest are cancelled; cancel it in the Robinhood
        app. Given an ``account_number``, every open order whose record can be read, one with no
        usable id included, must name that account, checked before the first cancel: an order in
        another account, or naming none, cancels nothing. An order the history lists more than
        once is cancelled, counted and returned once.

        Each order is cancelled by its id, with the POST ``cancel_stock_order`` sends, in the order
        read, resent only after a 401, never after a timeout, and its reply is read as
        ``cancel_stock_order`` reads it. A failed cancel doesn't stop the rest: every open order it
        can name is tried, then ``CancelAllError`` names the ids cancelled and the ids that failed,
        such as an order that filled between the read and its cancel, and counts the open orders it
        couldn't name. A cancel whose success reply can't be read as an order, or is a non-empty
        object with no order id, fails as ``UnexpectedResponseError``, and the run goes on:
        Robinhood may have accepted it. A cancel answered 429 or 503 fails as ``RetryLaterError``
        too, and the run goes on to the next. So does a cancel whose session refresh, before it or
        after its 401, is answered 429 or 503, and the session's renewals are then held off for the
        wait: a later cancel that needs one fails as ``RetryLaterError`` without sending the refresh
        again.

        Only a ``RequestFailedError`` counts as a failed cancel: any other exception, such as a
        session renewal that needs a full login, stops the run at once and sends none of the rest. A
        note on it says the cancel it stopped may have been accepted and counts the orders
        cancelled, failed, not attempted and not named, but names no id; a ``KeyboardInterrupt`` or
        a task cancellation carries no such note. The orders cancelled stay cancelled; call this
        again to cancel the rest, or read ``get_all_stock_orders`` for the orders that still have
        a ``cancel`` URL.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, as read before cancelling, when every cancel succeeded and every
            open order could be named; ``[]`` when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
            UnexpectedResponseError: Given an ``account_number``, an open order's ``account``
                URL isn't that account's: Robinhood didn't keep to the account asked for. No
                cancel is sent; ``body`` holds the order, and the message names no account.
            CancelAllError: After every cancel was tried, at least one had failed, or an open
                order's id or record couldn't be read, so it wasn't cancelled. The first failed
                cancel is its ``__cause__``; with none, an ``UnexpectedResponseError`` whose
                ``body`` holds the records not cancelled. ``uncancelled`` counts them; cancel
                them in the Robinhood app.
            RequestFailedError: A page's request failed; no cancel is sent. Its kind, such
                as ``RequestRefusedError`` for an error status, says how.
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
        365 days, counted in US Eastern Time, are read: the read starts 365 days and 12 hours
        before the call, so a daylight-saving change can't shorten the window. An open order
        last updated more than about 365 days ago is not returned. As of 2026-11, Robinhood's
        glossary (https://robinhood.com/us/en/support/articles/360001215323/) gives a 90-day
        expiry for good-til-canceled limit orders, and none for stop-loss, stop-limit or
        trailing-stop orders, so an open order last updated more than about 365 days ago can be
        a good-til-canceled stop.
        ``cancel_all_stock_orders`` reads without this bound.

        With no ``account_number``, the open orders of every account are read; with one,
        only that account's.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, in Robinhood's order; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
            RequestFailedError: A page's request failed; no partial list is returned. Its
                kind, such as ``RequestRefusedError`` for an error status, says how.
            UnreadableFieldError: An open order holds a value a field can't read. A closed
                order is never read into a model, so one with such a value is left out.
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
            RequestFailedError: The cancel failed: a refusal or a server error as
                ``RequestRefusedError`` with Robinhood's status and body (a 429 or 503 as
                ``RetryLaterError``), a timeout as ``RequestTimeoutError``. Only a 401 resends the
                POST, once, after the session is renewed. A success reply that can't be read as
                an order, or is a non-empty object with no order id, raises
                ``UnexpectedResponseError`` with the status and the reply as ``body``. In that
                case, or after a timeout, a dropped connection or a 5xx once the POST was sent,
                the cancel may have been accepted, so re-read the order rather than cancel it
                again.
        """
        return await self._run(cancel_order(self._state, order_id))

    @requires_login
    async def cancel_all_stock_orders(
        self, *, account_number: str | None = None
    ) -> list[StockOrder]:
        """Cancel every open stock order, one at a time, in the order read.

        The open orders are those Robinhood still lets you cancel: an order is open when it has
        a ``cancel`` URL. Unlike ``get_all_open_stock_orders``, which reads only the orders
        updated in about the last 365 days, this reads the whole order history, every page of
        it, so an open order last updated more than 365 days ago is cancelled too. As of 2026-11,
        Robinhood's glossary (https://robinhood.com/us/en/support/articles/360001215323/) gives
        no expiry for good-til-canceled stop-loss, stop-limit or trailing-stop orders, so such an
        order can still be open.

        With no ``account_number``, the open orders of every account are cancelled; with one, only
        that account's. An open order with no id, an id that is empty or holds a character other
        than an ASCII letter, a digit or ``-``, or a record that can't be read, can't be named in a
        cancel: it is counted, not cancelled, and the rest are cancelled; cancel it in the Robinhood
        app. Given an ``account_number``, every open order whose record can be read, one with no
        usable id included, must name that account, checked before the first cancel: an order in
        another account, or naming none, cancels nothing. An order the history lists more than
        once is cancelled, counted and returned once.

        Each order is cancelled by its id, with the POST ``cancel_stock_order`` sends, in the order
        read, resent only after a 401, never after a timeout, and its reply is read as
        ``cancel_stock_order`` reads it. A failed cancel doesn't stop the rest: every open order it
        can name is tried, then ``CancelAllError`` names the ids cancelled and the ids that failed,
        such as an order that filled between the read and its cancel, and counts the open orders it
        couldn't name. A cancel whose success reply can't be read as an order, or is a non-empty
        object with no order id, fails as ``UnexpectedResponseError``, and the run goes on:
        Robinhood may have accepted it. A cancel answered 429 or 503 fails as ``RetryLaterError``
        too, and the run goes on to the next. So does a cancel whose session refresh, before it or
        after its 401, is answered 429 or 503, and the session's renewals are then held off for the
        wait: a later cancel that needs one fails as ``RetryLaterError`` without sending the refresh
        again.

        Only a ``RequestFailedError`` counts as a failed cancel: any other exception, such as a
        session renewal that needs a full login, stops the run at once and sends none of the rest. A
        note on it says the cancel it stopped may have been accepted and counts the orders
        cancelled, failed, not attempted and not named, but names no id; a ``KeyboardInterrupt`` or
        a task cancellation carries no such note. The orders cancelled stay cancelled; call this
        again to cancel the rest, or read ``get_all_stock_orders`` for the orders that still have
        a ``cancel`` URL.

        Args:
            account_number: Only this account's open orders.

        Returns:
            The open orders, as read before cancelling, when every cancel succeeded and every
            open order could be named; ``[]`` when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``; nothing is sent.
            ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
            UnexpectedResponseError: Given an ``account_number``, an open order's ``account``
                URL isn't that account's: Robinhood didn't keep to the account asked for. No
                cancel is sent; ``body`` holds the order, and the message names no account.
            CancelAllError: After every cancel was tried, at least one had failed, or an open
                order's id or record couldn't be read, so it wasn't cancelled. The first failed
                cancel is its ``__cause__``; with none, an ``UnexpectedResponseError`` whose
                ``body`` holds the records not cancelled. ``uncancelled`` counts them; cancel
                them in the Robinhood app.
            RequestFailedError: A page's request failed; no cancel is sent. Its kind, such
                as ``RequestRefusedError`` for an error status, says how.
        """
        return await self._run(cancel_all(self._state, account_number))
