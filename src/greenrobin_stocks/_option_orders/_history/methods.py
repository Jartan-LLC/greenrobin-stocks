"""The option order history and cancel methods of ``Client`` and ``AsyncClient``, each guarded.

Each method runs one routine. The two mixins hold the same methods with the same docstrings,
and nothing else, so the clients' member check finds no helper to clash with.
"""

import datetime
from collections.abc import Sequence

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
from greenrobin_stocks._orders.cancel_all import CancelAllProgress, noting_interrupt


class SyncMethods(SyncCore):
    """The option order history and cancel methods on ``Client``."""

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
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_option_order(self._state, order_id))

    @requires_login
    def get_all_open_option_orders(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionOrder]:
        """Read the default account's open option orders, or those of the account or accounts given.

        An open order is one Robinhood still lets the caller cancel. Only the orders updated in
        the last 365 days and 12 hours are read; as of November 2026, Robinhood keeps a
        good-til-canceled option order open for 90 days, so such an order is inside that window.
        An open order last updated earlier is not returned, but ``cancel_all_option_orders``
        reads the whole history and cancels it too. Without ``account_number``, the default
        account's open orders are read; given one number or several, only those accounts', each
        account's on its own, after one read of the account listing.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The orders with a ``cancel_url``, in the order of the accounts given, each account's
            records in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts,
                or an open order is of an account not asked for, or names none.
            UnreadableFieldError: An open order holds a value a field can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                that can't be read, or, given ``account_number``, has an ``account_number`` that
                isn't a string; or, without ``account_number``, the default account has no number
                or one that isn't ASCII letters and digits. A closed order is skipped unread.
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
            RequestFailedError: A request failed. Once the POST was sent, a failure Robinhood may
                have acted on (a 5xx, a timeout, a dropped connection, a 408 or a 409) carries a note
                that the cancel may have been accepted, so read the order back before cancelling it
                again; a refusal, or a failure before the POST was sent, carries none. A success
                reply that can't be read as an order, or is a non-empty object with no order id,
                raises ``UnexpectedResponseError`` with the reply as ``body`` and the same outcome
                ending its message, with no note.
        """
        return self._run(cancel_one_option_order(self._state, order_id))

    @requires_login
    def cancel_all_option_orders(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionOrder]:
        """Cancel the default account's open orders, or those of the account or accounts given.

        It reads each account's whole order history, not only the window
        ``get_all_open_option_orders`` reads, so it also cancels an open order last updated
        before that window, then cancels each open order by its id, in the order read. Without
        ``account_number``, the default account's open orders are cancelled; given one number or
        several, only those accounts'. The whole history of each account asked is read before the
        first cancel, and if any open order it can read is of an account not asked for, or names
        none, nothing is cancelled. An order the history lists more than once is cancelled once.

        Each order is cancelled as ``cancel_option_order`` cancels it. A cancel that raises
        ``RequestFailedError`` doesn't stop the rest: every open order with an id is tried, then
        ``CancelAllError`` names the ids cancelled and the ids that failed, such as an order that
        filled between the read and its cancel. A cancel whose reply can't be read counts as
        failed, though Robinhood may have accepted it. An open order with no id, or whose record
        can't be read, is counted in ``uncancelled``, not cancelled: cancel it in the Robinhood app.

        Any other exception, such as a session renewal that needs a full login, stops the run at
        once and sends none of the rest. An ``Exception``, a ``KeyboardInterrupt`` or a task
        cancellation that stops it once a cancel was sent carries a note counting the orders of
        each outcome. The orders cancelled stay cancelled, and the cancel it
        stopped during may have been accepted: call this again with the same ``account_number``
        to cancel the rest, or read ``get_all_option_orders`` with the same ``account_number`` for
        the orders that still have a ``cancel_url``; its Raises say when that read fails.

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
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no cancel is sent.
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
            RequestFailedError: The account listing or history read failed; no cancel is sent.
        """
        progress = CancelAllProgress()
        with noting_interrupt(progress):
            return self._run(
                cancel_open_option_orders(
                    self._state, account_number=account_number, progress=progress
                )
            )


class AsyncMethods(AsyncCore):
    """The option order history and cancel methods on ``AsyncClient``, as coroutines."""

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
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_option_order(self._state, order_id))

    @requires_login
    async def get_all_open_option_orders(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionOrder]:
        """Read the default account's open option orders, or those of the account or accounts given.

        An open order is one Robinhood still lets the caller cancel. Only the orders updated in
        the last 365 days and 12 hours are read; as of November 2026, Robinhood keeps a
        good-til-canceled option order open for 90 days, so such an order is inside that window.
        An open order last updated earlier is not returned, but ``cancel_all_option_orders``
        reads the whole history and cancels it too. Without ``account_number``, the default
        account's open orders are read; given one number or several, only those accounts', each
        account's on its own, after one read of the account listing.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            The orders with a ``cancel_url``, in the order of the accounts given, each account's
            records in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            RequestFailedError: A request failed.
            UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's hosts,
                or an open order is of an account not asked for, or names none.
            UnreadableFieldError: An open order holds a value a field can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                that can't be read, or, given ``account_number``, has an ``account_number`` that
                isn't a string; or, without ``account_number``, the default account has no number
                or one that isn't ASCII letters and digits. A closed order is skipped unread.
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
            RequestFailedError: A request failed. Once the POST was sent, a failure Robinhood may
                have acted on (a 5xx, a timeout, a dropped connection, a 408 or a 409) carries a note
                that the cancel may have been accepted, so read the order back before cancelling it
                again; a refusal, or a failure before the POST was sent, carries none. A success
                reply that can't be read as an order, or is a non-empty object with no order id,
                raises ``UnexpectedResponseError`` with the reply as ``body`` and the same outcome
                ending its message, with no note.
        """
        return await self._run(cancel_one_option_order(self._state, order_id))

    @requires_login
    async def cancel_all_option_orders(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[OptionOrder]:
        """Cancel the default account's open orders, or those of the account or accounts given.

        It reads each account's whole order history, not only the window
        ``get_all_open_option_orders`` reads, so it also cancels an open order last updated
        before that window, then cancels each open order by its id, in the order read. Without
        ``account_number``, the default account's open orders are cancelled; given one number or
        several, only those accounts'. The whole history of each account asked is read before the
        first cancel, and if any open order it can read is of an account not asked for, or names
        none, nothing is cancelled. An order the history lists more than once is cancelled once.

        Each order is cancelled as ``cancel_option_order`` cancels it. A cancel that raises
        ``RequestFailedError`` doesn't stop the rest: every open order with an id is tried, then
        ``CancelAllError`` names the ids cancelled and the ids that failed, such as an order that
        filled between the read and its cancel. A cancel whose reply can't be read counts as
        failed, though Robinhood may have accepted it. An open order with no id, or whose record
        can't be read, is counted in ``uncancelled``, not cancelled: cancel it in the Robinhood app.

        Any other exception, such as a session renewal that needs a full login, stops the run at
        once and sends none of the rest. An ``Exception``, a ``KeyboardInterrupt`` or a task
        cancellation that stops it once a cancel was sent carries a note counting the orders of
        each outcome. The orders cancelled stay cancelled, and the cancel it
        stopped during may have been accepted: call this again with the same ``account_number``
        to cancel the rest, or read ``get_all_option_orders`` with the same ``account_number`` for
        the orders that still have a ``cancel_url``; its Raises say when that read fails.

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
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default; no cancel is sent.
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
            RequestFailedError: The account listing or history read failed; no cancel is sent.
        """
        progress = CancelAllProgress()
        with noting_interrupt(progress):
            return await self._run(
                cancel_open_option_orders(
                    self._state, account_number=account_number, progress=progress
                )
            )
