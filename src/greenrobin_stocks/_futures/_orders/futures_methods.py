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

        The cancel acts on a real order: there is no sandbox. It reads the login's futures
        account, then sends a POST to Robinhood's cancel endpoint for the id, with the
        account's id in its body. The POST is never sent twice after a timeout, a lost
        connection or any answer but a 401; after a 401 it is sent once more with the renewed
        session. When it fails, read the orders with ``get_all_futures_orders`` before
        cancelling again.

        Args:
            order_id: The order's id, as a futures order's ``orderId`` gives it; surrounding
                spaces are ignored.

        Returns:
            The order Robinhood sends back, or ``None`` when its answer is empty: no body, or
            an empty object. Its ``orderId`` isn't compared with ``order_id``: that the
            reply names the cancelled order is not yet confirmed against Robinhood. ``None``
            means only that Robinhood accepted the request, not that the order is cancelled:
            read it with ``get_all_futures_orders`` to confirm.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            NoContractAccountError: The login has no futures account; nothing is sent after
                the accounts read.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
            RequestFailedError: A request failed: its kind, such as ``RequestRefusedError``
                for a refusal with Robinhood's status and body, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: The futures account's fields can't be read; no cancel is
                sent.
            UnexpectedResponseError: Also when Robinhood's 2xx answer isn't an order: it
                can't be read as one, or holds no ``orderId``. The cancel may have been
                accepted; ``status`` and ``body`` hold the answer.
            IncompleteResponseError: The futures account has no id; nothing further is sent.
        """
        return self._run(send_futures_cancel(self._state, order_id))


class AsyncMethods(AsyncCore):
    """The futures order methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def cancel_futures_order(self, order_id: str) -> FuturesOrder | None:
        """Cancel one futures order of the login's futures account, by its id.

        The cancel acts on a real order: there is no sandbox. It reads the login's futures
        account, then sends a POST to Robinhood's cancel endpoint for the id, with the
        account's id in its body. The POST is never sent twice after a timeout, a lost
        connection or any answer but a 401; after a 401 it is sent once more with the renewed
        session. When it fails, read the orders with ``get_all_futures_orders`` before
        cancelling again.

        Args:
            order_id: The order's id, as a futures order's ``orderId`` gives it; surrounding
                spaces are ignored.

        Returns:
            The order Robinhood sends back, or ``None`` when its answer is empty: no body, or
            an empty object. Its ``orderId`` isn't compared with ``order_id``: that the
            reply names the cancelled order is not yet confirmed against Robinhood. ``None``
            means only that Robinhood accepted the request, not that the order is cancelled:
            read it with ``get_all_futures_orders`` to confirm.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            NoContractAccountError: The login has no futures account; nothing is sent after
                the accounts read.
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty once trimmed, holds whitespace, a control
                character, a backslash, ``/``, ``?``, ``#``, ``,`` or ``%``, or is ``.`` or ``..``;
                nothing is sent.
            RequestFailedError: A request failed: its kind, such as ``RequestRefusedError``
                for a refusal with Robinhood's status and body, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: The futures account's fields can't be read; no cancel is
                sent.
            UnexpectedResponseError: Also when Robinhood's 2xx answer isn't an order: it
                can't be read as one, or holds no ``orderId``. The cancel may have been
                accepted; ``status`` and ``body`` hold the answer.
            IncompleteResponseError: The futures account has no id; nothing further is sent.
        """
        return await self._run(send_futures_cancel(self._state, order_id))
