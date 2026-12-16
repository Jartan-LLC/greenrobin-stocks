"""The stock open-order and cancel methods of ``Client`` and ``AsyncClient``, each guarded.

Each method runs one routine. Both mixins hold the same methods with the same
docstrings, and nothing else, so the clients' member check finds no helper to clash with.
"""

from collections.abc import Sequence

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._orders.cancel_all import CancelAllProgress, noting_interrupt
from greenrobin_stocks._stock_orders._cancels.routines import (
    cancel_all,
    cancel_order,
    open_orders,
)
from greenrobin_stocks._stock_orders._history import StockOrder


class SyncMethods(SyncCore):
    """The stock open-order and cancel methods on ``Client``."""

    @requires_login
    def get_all_open_stock_orders(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockOrder]:
        """Read the stock orders still open: those Robinhood still lets you cancel.

        An order is open when it has a ``cancel`` URL. Only the orders updated in about the last
        365 days, counted in US Eastern Time, are read. An older order that is still open is not
        returned. As of November 2026, Robinhood's glossary
        (https://robinhood.com/us/en/support/articles/360001215323/) gives stop-loss, stop-limit and
        trailing-stop orders no expiry, so an older order that is still open can be a
        good-til-canceled stop. ``cancel_all_stock_orders`` reads the whole history.

        The open orders read are the default account's, or those of the account or accounts
        given. The account listing is read first, to find the default or to match each number
        given; up to 12 accounts are read with one request.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The open orders, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts,
                or an open order is of an account not asked for, or names none.
            UnreadableFieldError: An open order holds a value a field can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                that can't be read, or, given ``account_number``, has an ``account_number`` that
                isn't a string; or, without ``account_number``, the default account has no number
                or one that isn't ASCII letters and digits. A closed order is skipped unread.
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
            RequestFailedError: A request failed. Once the POST was sent, a failure Robinhood may
                have acted on (a 5xx, a 3xx redirect left unfollowed, a timeout, a dropped
                connection, a 408 or a 409) carries a note that the cancel may have been accepted,
                so read the order back before cancelling it again; any other 4xx refusal, or a
                failure before the POST was sent, carries none.
                A success reply that can't be read as an order, or is a non-empty object with no
                order id, raises ``UnexpectedResponseError`` with the reply as ``body`` and the same
                outcome ending its message, with no note.
        """
        return self._run(cancel_order(self._state, order_id))

    @requires_login
    def cancel_all_stock_orders(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockOrder]:
        """Cancel the open stock orders of the default account, or of the account or accounts given.

        An order is open when it has a ``cancel`` URL. Unlike ``get_all_open_stock_orders``, which
        reads only the orders updated in about the last 365 days, this reads the whole order
        history before the first cancel, so an old good-til-canceled stop that is still open is
        cancelled too.

        The account listing is read first, to find the default or to match each number given;
        up to 12 accounts are read with one request. If any open order it can read is of an
        account not asked for, or names none, nothing is cancelled. An order the history lists
        more than once is cancelled once.

        The orders are cancelled one at a time, in the order read, each as ``cancel_stock_order``
        cancels it. A cancel that raises
        ``RequestFailedError`` doesn't stop the rest: one whose reply can't be read counts as
        failed, though Robinhood may have accepted it, and a cancel answered 429 or 503 fails as
        ``RetryLaterError``. After a session refresh answered 429 or 503, a later cancel that needs
        a refresh fails as ``RetryLaterError`` without sending it until the wait ends. An open order
        with no usable id, or whose record can't be read, is counted, not cancelled: cancel it in
        the Robinhood app.

        Any other exception, such as a session renewal that needs a full login, stops the run at
        once and sends none of the rest; an ``Exception``, a ``KeyboardInterrupt`` or a task
        cancellation that stops it once a cancel was sent carries a note counting the orders of
        each outcome. The orders cancelled stay cancelled, and the cancel it stopped during may
        have been accepted: call this again with the same ``account_number`` to cancel the rest,
        or read ``get_all_stock_orders`` with the same ``account_number`` for the orders that
        still have a ``cancel`` URL; its Raises say when that read fails.

        Args:
            account_number: The account or accounts to cancel in (a ``str``, or a sequence of
                ``str``); ``None`` cancels the default account's open orders.

        Returns:
            The open orders, as read before cancelling, when every cancel succeeded and every
            open order could be named; ``[]`` when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too; no cancel is sent.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``;
                no cancel is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default; no cancel is sent.
            UnreadableFieldError: A listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; no cancel is sent.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; no cancel is sent. An open order is of an account not asked for, or names
                none; no cancel is sent, ``body`` holds the order, and the message names no
                account.
            CancelAllError: After every cancel was tried, at least one had failed or an open order
                couldn't be named. Its ``cancelled_ids``, ``failed_ids`` and ``uncancelled`` say
                which. A cancel that failed once its POST was sent may have been accepted, so
                read the open orders before cancelling it again.
            RequestFailedError: A page's request failed; no cancel is sent.
        """
        progress = CancelAllProgress()
        with noting_interrupt(progress):
            return self._run(cancel_all(self._state, account_number, progress=progress))


class AsyncMethods(AsyncCore):
    """The stock open-order and cancel methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_open_stock_orders(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockOrder]:
        """Read the stock orders still open: those Robinhood still lets you cancel.

        An order is open when it has a ``cancel`` URL. Only the orders updated in about the last
        365 days, counted in US Eastern Time, are read. An older order that is still open is not
        returned. As of November 2026, Robinhood's glossary
        (https://robinhood.com/us/en/support/articles/360001215323/) gives stop-loss, stop-limit and
        trailing-stop orders no expiry, so an older order that is still open can be a
        good-til-canceled stop. ``cancel_all_stock_orders`` reads the whole history.

        The open orders read are the default account's, or those of the account or accounts
        given. The account listing is read first, to find the default or to match each number
        given; up to 12 accounts are read with one request.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The open orders, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts,
                or an open order is of an account not asked for, or names none.
            UnreadableFieldError: An open order holds a value a field can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                that can't be read, or, given ``account_number``, has an ``account_number`` that
                isn't a string; or, without ``account_number``, the default account has no number
                or one that isn't ASCII letters and digits. A closed order is skipped unread.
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
            RequestFailedError: A request failed. Once the POST was sent, a failure Robinhood may
                have acted on (a 5xx, a 3xx redirect left unfollowed, a timeout, a dropped
                connection, a 408 or a 409) carries a note that the cancel may have been accepted,
                so read the order back before cancelling it again; any other 4xx refusal, or a
                failure before the POST was sent, carries none.
                A success reply that can't be read as an order, or is a non-empty object with no
                order id, raises ``UnexpectedResponseError`` with the reply as ``body`` and the same
                outcome ending its message, with no note.
        """
        return await self._run(cancel_order(self._state, order_id))

    @requires_login
    async def cancel_all_stock_orders(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockOrder]:
        """Cancel the open stock orders of the default account, or of the account or accounts given.

        An order is open when it has a ``cancel`` URL. Unlike ``get_all_open_stock_orders``, which
        reads only the orders updated in about the last 365 days, this reads the whole order
        history before the first cancel, so an old good-til-canceled stop that is still open is
        cancelled too.

        The account listing is read first, to find the default or to match each number given;
        up to 12 accounts are read with one request. If any open order it can read is of an
        account not asked for, or names none, nothing is cancelled. An order the history lists
        more than once is cancelled once.

        The orders are cancelled one at a time, in the order read, each as ``cancel_stock_order``
        cancels it. A cancel that raises
        ``RequestFailedError`` doesn't stop the rest: one whose reply can't be read counts as
        failed, though Robinhood may have accepted it, and a cancel answered 429 or 503 fails as
        ``RetryLaterError``. After a session refresh answered 429 or 503, a later cancel that needs
        a refresh fails as ``RetryLaterError`` without sending it until the wait ends. An open order
        with no usable id, or whose record can't be read, is counted, not cancelled: cancel it in
        the Robinhood app.

        Any other exception, such as a session renewal that needs a full login, stops the run at
        once and sends none of the rest; an ``Exception``, a ``KeyboardInterrupt`` or a task
        cancellation that stops it once a cancel was sent carries a note counting the orders of
        each outcome. The orders cancelled stay cancelled, and the cancel it stopped during may
        have been accepted: call this again with the same ``account_number`` to cancel the rest,
        or read ``get_all_stock_orders`` with the same ``account_number`` for the orders that
        still have a ``cancel`` URL; its Raises say when that read fails.

        Args:
            account_number: The account or accounts to cancel in (a ``str``, or a sequence of
                ``str``); ``None`` cancels the default account's open orders.

        Returns:
            The open orders, as read before cancelling, when every cancel succeeded and every
            open order could be named; ``[]`` when none is open, and then no cancel is sent.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too; no cancel is sent.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``;
                no cancel is sent.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or
                lists several and marks none or several as the default; no cancel is sent.
            UnreadableFieldError: A listed entry isn't a JSON object, or, without
                ``account_number``, has an ``is_default`` that can't be read, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits; no cancel is sent.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
                hosts; no cancel is sent. An open order is of an account not asked for, or names
                none; no cancel is sent, ``body`` holds the order, and the message names no
                account.
            CancelAllError: After every cancel was tried, at least one had failed or an open order
                couldn't be named. Its ``cancelled_ids``, ``failed_ids`` and ``uncancelled`` say
                which. A cancel that failed once its POST was sent may have been accepted, so
                read the open orders before cancelling it again.
            RequestFailedError: A page's request failed; no cancel is sent.
        """
        progress = CancelAllProgress()
        with noting_interrupt(progress):
            return await self._run(cancel_all(self._state, account_number, progress=progress))
