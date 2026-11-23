"""``stream_quotes`` on both clients: the opening run through the client, the stream wrapped."""

from greenrobin_stocks._core import (
    AsyncCore,
    Connection,
    SyncCore,
    close_connection,
    requires_login,
)
from greenrobin_stocks._market_data import Symbols
from greenrobin_stocks._streaming.opening import open_subscription
from greenrobin_stocks._streaming.streams import AsyncQuoteStream, QuoteStream


class SyncMethods(SyncCore):
    """The streaming methods on ``Client``."""

    @requires_login
    def stream_quotes(self, input_symbols: Symbols) -> QuoteStream:
        """Subscribe to quote updates for a set of stock symbols, and return the stream.

        The call checks the symbols, looks them up with one quotes request per 500 symbols,
        reads a stream token, opens one connection to Robinhood's quote stream and sends every
        symbol in one subscription; it returns without waiting for an update. The connection
        takes the proxy the client's other calls take: ``HTTPS_PROXY`` and ``NO_PROXY`` from the
        environment, or the proxy of an ``http_client=``. The library sets no limit on how
        many symbols one subscription takes, and Robinhood's limit, if any, is not known.
        Each symbol is trimmed and upper-cased, and subscribed once, in the order first asked.

        Iterating the stream gives one ``StockQuoteUpdate`` per update, for one symbol, in
        the order they arrive, blocking the calling thread while it waits. Each update
        holds only what its message carries: a field it doesn't carry reads ``None``, and
        nothing is merged from an earlier update. An update comes only under a symbol as it
        was sent: an event Robinhood sends under another spelling, such as ``BRK/B`` for
        ``BRK.B``, is dropped, so that symbol gives no update, and the stream raises no
        ``QuoteStreamTimeoutError`` either while Robinhood's keepalives arrive. Whether
        Robinhood respells any symbol isn't known.

        A quiet market isn't an error: when observed, Robinhood's stream sent a keepalive
        every few seconds when it had nothing else, and the library sends its own every 30
        seconds while the loop waits for the next update. It sends nothing while the caller's
        code runs between updates, so a loop that spends a minute or more on one update may
        find that Robinhood ended the stream. The loop ends normally only after the caller
        stops the stream; every other end raises from it: ``QuoteStreamEndedError`` when
        Robinhood ends the stream, refuses a message or sends one the library can't read,
        when the connection is lost (a write Robinhood hasn't taken within the client's write
        timeout counts as lost), or when the session ends it; ``QuoteStreamTimeoutError``
        when no message of any kind arrives for 150 seconds; ``UnreadableFieldError`` for an
        update whose field can't be read, and the other updates of its message are lost with
        it. ``except QuoteStreamError`` catches the first two, which derive from it, but not
        ``UnreadableFieldError``. The connection is closed before any of them is raised. The
        150 seconds and the keepalive's 30 run on the client's clock, wall time by default,
        so a forward clock step of 150 seconds or more, after the computer sleeps or a time
        correction, raises the timeout too, and a backward step delays both the timeout and
        the keepalive by as much.

        Stop the stream with ``close()``, from any thread, or by leaving the ``with`` block
        that holds it, also when the block raises: the loop then ends with no exception and
        no further update. A bare ``for`` loop left early, with ``break`` or an exception,
        doesn't close the stream: call ``close()``, or use ``with``. An open stream keeps
        the process from exiting. Closing the client doesn't close its streams, and a stream
        closed only after its client may still keep the process from exiting: close each
        stream before the client. The library never reconnects or resubscribes: after a
        stream ends, subscribe again.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            The open stream.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
            ValueError: A symbol is empty after trimming or holds a comma, or the set is
                empty; nothing is sent.
            UnknownQuoteSymbolsError: Robinhood doesn't know one or more of the symbols;
                nothing is subscribed, not even the known ones.
            IncompleteResponseError: The lookup or the stream token read lacks a field.
            UnreadableFieldError: The stream token read's answer, its ``data`` or its
                ``data.data`` isn't a JSON object, or its token isn't a string.
            UnexpectedResponseError: The lookup's answer has no ``results`` list, or doesn't
                match the symbols one to one; or the stream's opening got a success status
                other than 101.
            RequestFailedError: A request or the stream's opening failed, timed out or was
                refused.
            QuoteStreamEndedError: Robinhood ended the stream, or refused a message or sent
                one the library can't read, before the subscription was sent.
        """
        opened: list[Connection] = []
        try:
            return QuoteStream(
                self._state, self._run(open_subscription(self._state, input_symbols, opened))
            )
        except BaseException:
            # An interrupt raised in the opening's own code, between two effects, skips
            # ``closing``; closing an already closed connection does nothing.
            for connection in opened:
                self._run(close_connection(connection))
            raise


class AsyncMethods(AsyncCore):
    """The streaming methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def stream_quotes(self, input_symbols: Symbols) -> AsyncQuoteStream:
        """Subscribe to quote updates, as ``Client.stream_quotes`` does, and return the stream.

        Awaiting the call gives an ``AsyncQuoteStream``: ``async for`` gives the same
        updates in the same order, and every wait (the lookup, the opening, each update and
        the close) is awaited, so other tasks keep running. As on ``Client``, the connection
        takes the proxy the client's other calls take. The library sets no limit on how
        many symbols one subscription takes. Each update holds only what its message
        carries, and comes only under a symbol as it was sent: as on ``Client``, an event
        under another spelling is dropped, so that symbol gives no update and no timeout.

        A quiet market isn't an error. As on ``Client``, the library sends its keepalive
        only while the loop waits for the next update. Every end but a stop raises as on
        ``Client``: ``QuoteStreamEndedError`` when the stream ends,
        ``QuoteStreamTimeoutError`` when no message of any kind arrives for 150 seconds,
        which a forward step of the client's clock can raise too and a backward step delays,
        with the keepalive, as on ``Client``;
        ``UnreadableFieldError`` for an update whose field can't be read, and the other
        updates of its message are lost with it. As on ``Client``, ``except QuoteStreamError``
        catches the first two but not ``UnreadableFieldError``. Stop the stream with
        ``aclose()``, from any task, or by leaving the ``async with`` block that holds it;
        cancelling the task awaiting the next update closes the connection, and the
        cancellation propagates. An ``async for`` loop left early doesn't close the stream:
        await ``aclose()``, or use ``async with``. Closing the client cuts the connection of a
        stream still open, which then raises ``QuoteStreamEndedError``: close each stream
        before the client. The library never reconnects or resubscribes: after a stream ends,
        subscribe again.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            The open stream.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
            ValueError: A symbol is empty after trimming or holds a comma, or the set is
                empty; nothing is sent.
            UnknownQuoteSymbolsError: Robinhood doesn't know one or more of the symbols;
                nothing is subscribed, not even the known ones.
            IncompleteResponseError: The lookup or the stream token read lacks a field.
            UnreadableFieldError: The stream token read's answer, its ``data`` or its
                ``data.data`` isn't a JSON object, or its token isn't a string.
            UnexpectedResponseError: The lookup's answer has no ``results`` list, or doesn't
                match the symbols one to one; or the stream's opening got a success status
                other than 101.
            RequestFailedError: A request or the stream's opening failed, timed out or was
                refused.
            QuoteStreamEndedError: Robinhood ended the stream, or refused a message or sent
                one the library can't read, before the subscription was sent.
        """
        # No ``opened`` list to close: here an interrupt arrives as a cancellation at an
        # await, and every await after the connection opens is a connection effect, which
        # closes it on one.
        subscription = await self._run(open_subscription(self._state, input_symbols, []))
        return AsyncQuoteStream(self._state, subscription)
