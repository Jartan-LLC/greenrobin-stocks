"""The futures cancel method of ``Client`` and ``AsyncClient``.

The mixins hold nothing else, so the clients' member check finds no helper to clash with.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._futures._orders.futures_cancel import send_futures_cancel
from greenrobin_stocks._futures._reads.futures_models import FuturesOrder


class SyncMethods(SyncCore):
    """The futures order methods on ``Client``."""

    @requires_login
    def cancel_futures_order(self, order_id: str) -> FuturesOrder | None:
        """Cancel one futures order of the login's futures account.

        The cancel acts on a real order: there is no sandbox. The futures account is read first,
        then one POST is sent, resent only after a 401. When the call fails, read the orders with
        ``get_all_futures_orders`` before cancelling again.

        Args:
            order_id: The order's id, such as a ``FuturesOrder``'s ``order_id``; sent as given.

        Returns:
            The order Robinhood sends back, or ``None`` when it answers with no body or ``{}``. Its
            ``order_id`` isn't compared with the argument. ``None`` means only that Robinhood
            accepted the request, not that the order is cancelled: read it with
            ``get_all_futures_orders`` and check its ``.raw["orderState"]`` to confirm.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            NoContractAccountError: The login has no futures account; no cancel is sent.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the login;
                no cancel is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII letter,
                a digit or ``-``; nothing is sent.
            RequestFailedError: A request failed. Once the POST was sent, a failure Robinhood may
                have acted on (a 5xx, a 3xx redirect left unfollowed, a timeout, a dropped
                connection, a 408 or a 409) carries a note that the cancel may have been accepted,
                so read the order back before cancelling it again; any other 4xx refusal, or a
                failure before the POST was sent, carries none.
            UnreadableFieldError: The futures account holds a value a field can't read; no cancel
                is sent.
            UnexpectedResponseError: An account entry isn't an object, or a page of the accounts
                list isn't a page of results or links off Robinhood's hosts; no cancel is sent. Or
                Robinhood's 2xx answer can't be read as an order, or holds no ``orderId``. The
                cancel may have been accepted; ``status`` and ``body`` hold the answer, and the
                message ends with the outcome the note would give, with no note attached.
            IncompleteResponseError: The futures account has no id; no cancel is sent.
        """
        return self._run(send_futures_cancel(self._state, order_id))


class AsyncMethods(AsyncCore):
    """The futures order methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def cancel_futures_order(self, order_id: str) -> FuturesOrder | None:
        """Cancel one futures order of the login's futures account.

        The cancel acts on a real order: there is no sandbox. The futures account is read first,
        then one POST is sent, resent only after a 401. When the call fails, read the orders with
        ``get_all_futures_orders`` before cancelling again.

        Args:
            order_id: The order's id, such as a ``FuturesOrder``'s ``order_id``; sent as given.

        Returns:
            The order Robinhood sends back, or ``None`` when it answers with no body or ``{}``. Its
            ``order_id`` isn't compared with the argument. ``None`` means only that Robinhood
            accepted the request, not that the order is cancelled: read it with
            ``get_all_futures_orders`` and check its ``.raw["orderState"]`` to confirm.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            NoContractAccountError: The login has no futures account; no cancel is sent.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the login;
                no cancel is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII letter,
                a digit or ``-``; nothing is sent.
            RequestFailedError: A request failed. Once the POST was sent, a failure Robinhood may
                have acted on (a 5xx, a 3xx redirect left unfollowed, a timeout, a dropped
                connection, a 408 or a 409) carries a note that the cancel may have been accepted,
                so read the order back before cancelling it again; any other 4xx refusal, or a
                failure before the POST was sent, carries none.
            UnreadableFieldError: The futures account holds a value a field can't read; no cancel
                is sent.
            UnexpectedResponseError: An account entry isn't an object, or a page of the accounts
                list isn't a page of results or links off Robinhood's hosts; no cancel is sent. Or
                Robinhood's 2xx answer can't be read as an order, or holds no ``orderId``. The
                cancel may have been accepted; ``status`` and ``body`` hold the answer, and the
                message ends with the outcome the note would give, with no note attached.
            IncompleteResponseError: The futures account has no id; no cancel is sent.
        """
        return await self._run(send_futures_cancel(self._state, order_id))
