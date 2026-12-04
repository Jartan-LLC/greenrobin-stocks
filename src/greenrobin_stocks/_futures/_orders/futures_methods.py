"""The futures order methods of ``Client`` and ``AsyncClient``: each guarded, over one routine.

The two mixins hold the same methods with the same docstrings, and nothing else.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._futures._orders.futures_cancel import send_futures_cancel
from greenrobin_stocks._futures._reads.futures_models import FuturesOrder


class SyncMethods(SyncCore):
    """The futures order methods on ``Client``."""

    @requires_login
    def cancel_futures_order(self, order_id: str) -> FuturesOrder | None:
        """Cancel one futures order of the login's futures account, by its id.

        The cancel acts on a real order: there is no sandbox. The POST is not sent again
        after a timeout, a lost connection or any error status but a 401. When the call
        fails, read the orders with ``get_all_futures_orders`` before cancelling again.

        Args:
            order_id: The order's id, as a futures order's ``orderId`` gives it; surrounding
                spaces are ignored.

        Returns:
            The order Robinhood sends back, or ``None`` when its answer is empty: no body, or
            an empty object. Its ``orderId`` isn't compared with ``order_id``. ``None`` means
            only that Robinhood accepted the request, not that the order is cancelled: read
            it with ``get_all_futures_orders`` and check its ``.raw["orderState"]`` to confirm.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            NoContractAccountError: The login has no futures account; no cancel is sent.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the login;
                no cancel is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty once trimmed, or can't be sent as given, such as
                ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken. Nothing is
                sent.
            RequestFailedError: A request failed.
            UnreadableFieldError: The futures account's fields can't be read; no cancel is
                sent.
            UnexpectedResponseError: An account entry isn't an object, or a page of the
                accounts list isn't a page of results or links off Robinhood's hosts; no cancel
                is sent. Also when Robinhood's 2xx answer isn't an order: it can't be read as
                one, or holds no ``orderId``. The cancel may have been accepted; ``status``
                and ``body`` hold the answer.
            IncompleteResponseError: The futures account has no id; no cancel is sent.
        """
        return self._run(send_futures_cancel(self._state, order_id))


class AsyncMethods(AsyncCore):
    """The futures order methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def cancel_futures_order(self, order_id: str) -> FuturesOrder | None:
        """Cancel one futures order of the login's futures account, by its id.

        The cancel acts on a real order: there is no sandbox. The POST is not sent again
        after a timeout, a lost connection or any error status but a 401. When the call
        fails, read the orders with ``get_all_futures_orders`` before cancelling again.

        Args:
            order_id: The order's id, as a futures order's ``orderId`` gives it; surrounding
                spaces are ignored.

        Returns:
            The order Robinhood sends back, or ``None`` when its answer is empty: no body, or
            an empty object. Its ``orderId`` isn't compared with ``order_id``. ``None`` means
            only that Robinhood accepted the request, not that the order is cancelled: read
            it with ``get_all_futures_orders`` and check its ``.raw["orderState"]`` to confirm.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            NoContractAccountError: The login has no futures account; no cancel is sent.
            MultipleProductAccountsError: Robinhood lists several futures accounts for the login;
                no cancel is sent.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty once trimmed, or can't be sent as given, such as
                ``"a/b"``, ``"a,b"`` or ``".."``; the message names the rule broken. Nothing is
                sent.
            RequestFailedError: A request failed.
            UnreadableFieldError: The futures account's fields can't be read; no cancel is
                sent.
            UnexpectedResponseError: An account entry isn't an object, or a page of the
                accounts list isn't a page of results or links off Robinhood's hosts; no cancel
                is sent. Also when Robinhood's 2xx answer isn't an order: it can't be read as
                one, or holds no ``orderId``. The cancel may have been accepted; ``status``
                and ``body`` hold the answer.
            IncompleteResponseError: The futures account has no id; no cancel is sent.
        """
        return await self._run(send_futures_cancel(self._state, order_id))
