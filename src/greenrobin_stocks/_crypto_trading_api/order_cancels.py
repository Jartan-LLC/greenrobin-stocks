"""Crypto orders cancelled through the official Crypto Trading API: one order, or every open one.

Every call is signed through ``signed``, and none falls back to the app's private crypto
endpoints or the session's request path. The cancels use v2 (``ORDERS_PATH``), since v1's
reads don't see the orders v1 places. v2's cancel takes no account number, and the single
cancel reads the order by id first (``_cancel``, through ``order_reads``).

For the cancels, ``_send_cancel`` says what a cancel's answer means, ``_cancel_all`` what the
run is given, ``_orders.cancel_all`` how it runs, and the client methods' docstrings what a
caller sees.
"""

from functools import partial

from greenrobin_stocks._core import REPORT_ANSWER, AsyncCore, ClientState, Routine, SyncCore
from greenrobin_stocks._crypto_trading_api.errors import CryptoApiKeysRefusedError
from greenrobin_stocks._crypto_trading_api.order_echo import differing_field
from greenrobin_stocks._crypto_trading_api.order_models import CryptoApiOrder
from greenrobin_stocks._crypto_trading_api.order_reads import open_items, read_order_answer
from greenrobin_stocks._crypto_trading_api.order_vocabulary import ORDERS_PATH
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._crypto_trading_api.signed import signed_exchange
from greenrobin_stocks._models.base import build
from greenrobin_stocks._orders.cancel_all import (
    CancelAllNames,
    CancelAllProgress,
    noting_interrupt,
    run,
    sort_open_orders,
)
from greenrobin_stocks._orders.ids import check_order_id
from greenrobin_stocks._request import UnexpectedResponseError
from greenrobin_stocks._request.entries import (
    CANCEL_OUTCOME,
    noting_outcome,
    reply_record,
    unreadable_reply,
)


def _cancel_path(order_id: str) -> str:
    return f"{ORDERS_PATH}{order_id}/cancel/"


def _send_cancel(
    state: ClientState, order_id: str, *, noted: bool
) -> Routine[CryptoApiOrder | None]:
    """Send the cancel of ``order_id``, already checked, once, and read its answer.

    The one place that decides what a cancel's 2xx answer means, for one cancel and for
    cancel-all alike. An order in the answer is compared with ``order_id`` by
    ``differing_field``, so the same id in another letter case names the same order.

    The single cancel's POST is sent inside ``noting_outcome`` (``noted``), as every other
    area's single cancel is, so a failure Robinhood may have acted on carries the cancel note.
    Cancel-all's is sent bare, since the run counts its failures. The answer is read outside
    the noted step, so an error for an answer that can't be read ends its message with the
    outcome and carries no second, duplicate note.

    Args:
        state: The client's state.
        order_id: The order's id, already checked.
        noted: Whether a failure of the POST carries the cancel note.

    Returns:
        The order Robinhood answers with, as it wrote it; ``None`` for an answer that holds
        no order: no body, ``{}`` or a JSON string, as v2 answers.

    Raises:
        RequestFailedError: The POST's, with the cancel note when ``noted``, as
            ``noting_outcome`` adds it.
        UnexpectedResponseError: The answer can't be decoded, isn't JSON (a ``text/plain``
            answer included), is JSON other than a string that can't be read as an order, or
            is a non-empty object with no order ``id`` or another order's; the cancel may
            have been accepted. ``status`` and ``body`` hold the answer, or ``None`` when it
            can't be decoded.
    """
    # v2 answers a cancel it took with a JSON string, not the order its spec gives, so a 2xx
    # JSON string is success, as an empty answer is; neither is read for what it says. Only
    # here is such an answer success. Any other body, a text/plain sentence or a gateway's
    # HTML page, may have come after the cancel was accepted.
    path = _cancel_path(order_id)
    url = OFFICIAL_HOST + path
    post = signed_exchange(state, "POST", path)
    try:
        answer = yield from (noting_outcome(post, url, CANCEL_OUTCOME) if noted else post)
    except UnexpectedResponseError as error:
        # The request path raises before there is an ``Answer`` for ``unreadable_reply``, so
        # its one form is written out here. With no status, httpx2 couldn't decode the
        # answer's content encoding.
        reason = "it can't be decoded" if error.status is None else "it isn't JSON"
        raise UnexpectedResponseError(
            method="POST",
            url=url,
            status=error.status,
            body=error.body,
            detail=(
                f"the reply can't be read as an order ({reason}); {REPORT_ANSWER}; {CANCEL_OUTCOME}"
            ),
        ) from error
    if answer.value is None or answer.value == {} or isinstance(answer.value, str):
        return None
    order = reply_record(
        answer,
        lambda value: build(CryptoApiOrder, value),
        lambda read: read.id,
        url=url,
        record="an order",
        outcome=CANCEL_OUTCOME,
    )
    if differing_field(order, {"id": order_id}) is not None:
        raise unreadable_reply(
            answer,
            url=url,
            record="an order",
            reason="it names another order",
            outcome=CANCEL_OUTCOME,
        )
    return order


def _cancel(state: ClientState, order_id: object) -> Routine[CryptoApiOrder | None]:
    """Check ``order_id``, confirm v2 knows it, then cancel it as ``_send_cancel`` does.

    The read only checks that v2 knows the id, which a cancel's JSON string reply can't say:
    v2 answers 404 for an id it doesn't know, and that refusal raises before any cancel is
    sent. The order read isn't built, so a value the model can't read doesn't stop the cancel.
    """
    checked = check_order_id(order_id)
    yield from read_order_answer(state, checked)
    return (yield from _send_cancel(state, checked, noted=True))


# A cancel answered 401 stops the run: every cancel left would be refused too.
_KEYS_REFUSED = (
    "Cancel-all stopped when an order's cancel was answered 401, taken as Robinhood"
    " refusing the keys or the signature, so the cancels left weren't sent."
)
_CANCEL_ALL = CancelAllNames(
    method="cancel_all_crypto_api_orders",
    account_number=False,
    read="get_all_open_crypto_api_orders",
    still_open="still stand",
    caveat="settling",
    orders_url=OFFICIAL_HOST + ORDERS_PATH,
    stops=((CryptoApiKeysRefusedError, _KEYS_REFUSED),),
)


def _cancel_all(
    state: ClientState, *, progress: CancelAllProgress
) -> Routine[list[CryptoApiOrder]]:
    """Cancel every open order it can name, by its id, in order, each once, whatever the others'.

    An open order the model can't read, or whose id can't name an order, is counted, not
    cancelled: refusing the run for it would block cancel-all for as long as Robinhood lists
    that order. An id listed twice is cancelled once. An answer ``_send_cancel`` refuses
    counts as a failed cancel, as a failed request does. A ``CryptoApiKeysRefusedError``
    stops the run, because every cancel left would get it too; any other exception that
    isn't a ``RequestFailedError`` stops it as well. Either propagates with a note counting
    each outcome, which names no order id (``docs/logging.md``). A ``KeyboardInterrupt`` or a
    task cancellation gets the same note from the method's guard around this routine, which
    reads ``progress``.

    Args:
        state: The client's state.
        progress: The call's progress, which the run updates around each cancel.

    Returns:
        The open orders read before cancelling, each once, as first read, when every open
        order was cancelled.

    Raises:
        CancelAllError: At least one cancel raised a ``RequestFailedError`` other than
            ``CryptoApiKeysRefusedError``, or at least one open order was counted; it is
            raised after the last cancel, chained to the first failed cancel, or, when none
            failed, to an ``UnexpectedResponseError`` for the open orders that can't be
            cancelled, whose ``body`` holds their records.
    """
    open_orders = sort_open_orders(
        (((), item) for item in (yield from open_items(state))),
        build=lambda item: build(CryptoApiOrder, item),
        order_id=lambda order: order.id,
    )
    send = partial(_send_cancel, noted=False)
    return (yield from run(state, open_orders, send, _CANCEL_ALL, progress))


class SyncMethods(SyncCore):
    """The official Crypto Trading API order cancels on ``Client``."""

    def cancel_crypto_api_order(self, order_id: str) -> CryptoApiOrder | None:
        """Cancel one crypto order on the API's account by its id.

        The account's number and the order are read first; a failure there sends no cancel. Then one
        POST is sent, once and never again. Unless Robinhood rejects it with a 4xx status other than
        a 408 or 409, 401 included, read the order with ``get_crypto_api_order_info`` before
        cancelling again: the cancel may have reached Robinhood.

        Args:
            order_id: The order's id, as Robinhood gave it.

        Returns:
            The order, when Robinhood answers with it; ``None`` when its answer holds no
            order, such as a JSON string, as v2 answers. ``None`` means Robinhood took the
            cancel, not that the order has ended: read it back with
            ``get_crypto_api_order_info`` until its state is ``canceled``, ``filled`` or
            ``failed``; an order that filled before the cancel took effect reads ``filled``.

        Raises:
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401) on
                the account read or the order read, and no cancel is sent, or on the cancel,
                which it refused; it carries no note.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text; no cancel is sent.
            RequestRefusedError: Robinhood refused the account read or the order read with another
                status, such as 404 for an order id it doesn't know, read before the cancel, and no
                cancel is sent; or it answered the cancel with another status. A 4xx other than a
                408 or 409 refuses it, such as for an order already cancelled, and carries no note.
                After a 5xx, a redirect left unfollowed, a 408 or a 409, the cancel may have been
                accepted, and the error carries a note saying so: read the order back before
                cancelling it again. Its ``status`` and ``body`` hold the answer.
            UnexpectedResponseError: The account or order answer isn't JSON, or the account
                answer isn't an object, and no cancel is sent; or Robinhood answered the
                cancel 2xx with a body that isn't JSON, such as a ``text/plain`` sentence or a
                gateway's HTML page, or with JSON other than a string that can't be read as
                an order or is a non-empty object with no order ``id`` or another order's, an
                id in another letter case naming the same order; the cancel may have been
                accepted. That outcome ends its message, with no note. Its ``status`` and
                ``body`` hold the answer.
            RequestTimeoutError: The account read or the order read got no answer in time,
                and no cancel is sent; or the cancel got none. A cancel that timed out after
                it was sent may have been accepted and carries a note saying so; one that
                timed out connecting wasn't sent and carries none.
            ConnectionFailedError: The account read or the order read couldn't reach
                Robinhood, and no cancel is sent; or the cancel couldn't. A connection that
                failed before the cancel was sent carries no note; one dropped after it was
                sent carries the note that the cancel may have been accepted.
        """
        return self._run(_cancel(self._state, order_id))

    def cancel_all_crypto_api_orders(self) -> list[CryptoApiOrder]:
        """Cancel every open crypto order on the API's account, one at a time.

        The account's number is read first, from the account the API keys belong to; its open
        orders are read and cancelled on that account. The open orders are read as
        ``get_all_open_crypto_api_orders`` reads them, then each is cancelled once, in the order
        read, and never resent; an order listed twice is cancelled once. A failed cancel doesn't
        stop the rest: every open order the call can name is tried, then ``CancelAllError``
        names the ids cancelled and the ids that failed, such as an order cancelled between the
        read and its cancel, whose cancel Robinhood refuses. A cancel whose answer makes
        ``cancel_crypto_api_order`` raise ``UnexpectedResponseError`` counts as failed, though
        Robinhood may have cancelled the order.

        It also tries to cancel the open orders placed in the Robinhood app or through the
        library's other crypto order methods, such as ``order_buy_crypto_limit``: Robinhood
        keeps them in the same order history.

        A cancel answered 401 (``CryptoApiKeysRefusedError``) stops the run, since every cancel
        left would be refused too, and the cancels left aren't sent. Any other exception that
        isn't a ``RequestFailedError`` stops it the same way, and the cancel it stopped may have
        been accepted. Either carries a note counting the orders cancelled, failed, not
        attempted and not cancellable, as does a ``KeyboardInterrupt`` or a task cancellation
        that stops it once a cancel was sent. An order counted as cancelled may still read open
        for a few seconds after its cancel is taken: read the open orders again with
        ``get_all_open_crypto_api_orders`` after a moment to see what is left.

        An open order the call can't read or name isn't cancelled, and ``CancelAllError`` counts
        it in ``uncancelled``. Cancel the order in the Robinhood app, or, for an order placed
        through the official API, with ``cancel_crypto_api_order`` by the id its placement returned.
        For one placed through the library's other crypto order methods, use
        ``cancel_crypto_order``. "A crypto cancel-all leaves an unreadable order" on the
        Troubleshooting page says how to find it with ``get_all_crypto_api_orders``. An ended order
        the model can't read is left out.

        Returns:
            The open orders as read before cancelling, each once, as first read, when each
            was cancelled; ``[]``, with no cancel sent, when none is open.

        Raises:
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or its
                ``next`` link leaves the official host or repeats a page, or the account answer
                isn't JSON or isn't an object; no cancel is sent.
            IncompleteResponseError: The account answer has no ``account_number``, or an empty
                one or one that isn't text; no cancel is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401) on
                the read, and no cancel is sent, or on a cancel, which stops the run with a
                note.
            CancelAllError: At least one cancel failed, or at least one open order couldn't
                be read or named, after every other cancel was sent; ``uncancelled`` counts
                the open orders not cancelled. A cancel that failed once its POST was sent may
                have been accepted, so read the open orders before cancelling it again.
            RequestRefusedError: Robinhood refused the account read or a page with another
                status; no cancel is sent.
            RequestTimeoutError: The account read or a page got no answer in time; no cancel is
                sent.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood; no
                cancel is sent.
        """
        progress = CancelAllProgress()
        with noting_interrupt(progress):
            return self._run(_cancel_all(self._state, progress=progress))


class AsyncMethods(AsyncCore):
    """The official Crypto Trading API order cancels on ``AsyncClient``, as coroutines."""

    async def cancel_crypto_api_order(self, order_id: str) -> CryptoApiOrder | None:
        """Cancel one crypto order on the API's account by its id.

        The account's number and the order are read first; a failure there sends no cancel. Then one
        POST is sent, once and never again. Unless Robinhood rejects it with a 4xx status other than
        a 408 or 409, 401 included, read the order with ``get_crypto_api_order_info`` before
        cancelling again: the cancel may have reached Robinhood.

        Args:
            order_id: The order's id, as Robinhood gave it.

        Returns:
            The order, when Robinhood answers with it; ``None`` when its answer holds no
            order, such as a JSON string, as v2 answers. ``None`` means Robinhood took the
            cancel, not that the order has ended: read it back with
            ``get_crypto_api_order_info`` until its state is ``canceled``, ``filled`` or
            ``failed``; an order that filled before the cancel took effect reads ``filled``.

        Raises:
            TypeError: ``order_id`` isn't a ``str``; nothing is sent.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``; nothing is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401) on
                the account read or the order read, and no cancel is sent, or on the cancel,
                which it refused; it carries no note.
            IncompleteResponseError: The account answer has no ``account_number``, or an
                empty one or one that isn't text; no cancel is sent.
            RequestRefusedError: Robinhood refused the account read or the order read with another
                status, such as 404 for an order id it doesn't know, read before the cancel, and no
                cancel is sent; or it answered the cancel with another status. A 4xx other than a
                408 or 409 refuses it, such as for an order already cancelled, and carries no note.
                After a 5xx, a redirect left unfollowed, a 408 or a 409, the cancel may have been
                accepted, and the error carries a note saying so: read the order back before
                cancelling it again. Its ``status`` and ``body`` hold the answer.
            UnexpectedResponseError: The account or order answer isn't JSON, or the account
                answer isn't an object, and no cancel is sent; or Robinhood answered the
                cancel 2xx with a body that isn't JSON, such as a ``text/plain`` sentence or a
                gateway's HTML page, or with JSON other than a string that can't be read as
                an order or is a non-empty object with no order ``id`` or another order's, an
                id in another letter case naming the same order; the cancel may have been
                accepted. That outcome ends its message, with no note. Its ``status`` and
                ``body`` hold the answer.
            RequestTimeoutError: The account read or the order read got no answer in time,
                and no cancel is sent; or the cancel got none. A cancel that timed out after
                it was sent may have been accepted and carries a note saying so; one that
                timed out connecting wasn't sent and carries none.
            ConnectionFailedError: The account read or the order read couldn't reach
                Robinhood, and no cancel is sent; or the cancel couldn't. A connection that
                failed before the cancel was sent carries no note; one dropped after it was
                sent carries the note that the cancel may have been accepted.
        """
        return await self._run(_cancel(self._state, order_id))

    async def cancel_all_crypto_api_orders(self) -> list[CryptoApiOrder]:
        """Cancel every open crypto order on the API's account, one at a time.

        The account's number is read first, from the account the API keys belong to; its open
        orders are read and cancelled on that account. The open orders are read as
        ``get_all_open_crypto_api_orders`` reads them, then each is cancelled once, in the order
        read, and never resent; an order listed twice is cancelled once. A failed cancel doesn't
        stop the rest: every open order the call can name is tried, then ``CancelAllError``
        names the ids cancelled and the ids that failed, such as an order cancelled between the
        read and its cancel, whose cancel Robinhood refuses. A cancel whose answer makes
        ``cancel_crypto_api_order`` raise ``UnexpectedResponseError`` counts as failed, though
        Robinhood may have cancelled the order.

        It also tries to cancel the open orders placed in the Robinhood app or through the
        library's other crypto order methods, such as ``order_buy_crypto_limit``: Robinhood
        keeps them in the same order history.

        A cancel answered 401 (``CryptoApiKeysRefusedError``) stops the run, since every cancel
        left would be refused too, and the cancels left aren't sent. Any other exception that
        isn't a ``RequestFailedError`` stops it the same way, and the cancel it stopped may have
        been accepted. Either carries a note counting the orders cancelled, failed, not
        attempted and not cancellable, as does a ``KeyboardInterrupt`` or a task cancellation
        that stops it once a cancel was sent. An order counted as cancelled may still read open
        for a few seconds after its cancel is taken: read the open orders again with
        ``get_all_open_crypto_api_orders`` after a moment to see what is left.

        An open order the call can't read or name isn't cancelled, and ``CancelAllError`` counts
        it in ``uncancelled``. Cancel the order in the Robinhood app, or, for an order placed
        through the official API, with ``cancel_crypto_api_order`` by the id its placement returned.
        For one placed through the library's other crypto order methods, use
        ``cancel_crypto_order``. "A crypto cancel-all leaves an unreadable order" on the
        Troubleshooting page says how to find it with ``get_all_crypto_api_orders``. An ended order
        the model can't read is left out.

        Returns:
            The open orders as read before cancelling, each once, as first read, when each
            was cancelled; ``[]``, with no cancel sent, when none is open.

        Raises:
            UnexpectedResponseError: A page isn't an object with a ``results`` list, or its
                ``next`` link leaves the official host or repeats a page, or the account answer
                isn't JSON or isn't an object; no cancel is sent.
            IncompleteResponseError: The account answer has no ``account_number``, or an empty
                one or one that isn't text; no cancel is sent.
            CryptoApiKeysMissingError: The client holds no keys; nothing is sent.
            CryptoApiKeysRefusedError: Robinhood refused the keys or the signature (401) on
                the read, and no cancel is sent, or on a cancel, which stops the run with a
                note.
            CancelAllError: At least one cancel failed, or at least one open order couldn't
                be read or named, after every other cancel was sent; ``uncancelled`` counts
                the open orders not cancelled. A cancel that failed once its POST was sent may
                have been accepted, so read the open orders before cancelling it again.
            RequestRefusedError: Robinhood refused the account read or a page with another
                status; no cancel is sent.
            RequestTimeoutError: The account read or a page got no answer in time; no cancel is
                sent.
            ConnectionFailedError: The account read or a page couldn't reach Robinhood; no
                cancel is sent.
        """
        progress = CancelAllProgress()
        with noting_interrupt(progress):
            return await self._run(_cancel_all(self._state, progress=progress))
