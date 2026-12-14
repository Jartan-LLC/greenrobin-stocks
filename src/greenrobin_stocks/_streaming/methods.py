"""``stream_quotes`` on both clients: the opening run through the client, the stream wrapped."""

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._market_data import Symbols
from greenrobin_stocks._streaming.opening import open_subscription
from greenrobin_stocks._streaming.owner import StreamOwner
from greenrobin_stocks._streaming.streams import AsyncQuoteStream, QuoteStream


class SyncMethods(SyncCore):
    """The streaming methods on ``Client``."""

    @requires_login
    def stream_quotes(self, input_symbols: Symbols) -> QuoteStream:
        """Subscribe to quote updates for a set of stock symbols, and return the stream.

        The call looks the symbols up, opens one connection to Robinhood's quote stream and
        subscribes every symbol, trimmed, upper-cased and once each; it returns without waiting
        for an update. The connection uses the client's proxy, as its other calls do.

        Iterating the stream gives one ``StockQuoteUpdate`` per update, in the order they
        arrive, blocking the calling thread while it waits.

        An update holds only what its message carries: a field it doesn't carry reads ``None``,
        and nothing is merged from an earlier update. An event Robinhood sends under another
        spelling of a symbol, such as ``BRK/B`` for ``BRK.B``, is dropped, so that symbol gives
        no update. The Limitations page lists what isn't known about Robinhood's stream.

        A quiet market isn't an error. The library keeps the connection alive only while the
        loop waits for the next update, so a loop that spends a minute or more on one update
        may find that Robinhood ended the stream.

        The loop ends normally only after the stream is stopped. Every other end closes the
        connection and raises from the loop: ``QuoteStreamEndedError`` when Robinhood ends the
        stream, refuses a message or sends one the library can't read, or when the connection
        is lost or the session ends it; ``QuoteStreamTimeoutError`` when no message of any kind
        arrives for 150 seconds on the client's clock, wall time by default, so a forward clock
        step of that much, as after the computer sleeps, raises it too; ``UnreadableFieldError``
        for an update with a field the library can't read, losing the other updates of its
        message. ``except QuoteStreamError`` catches the first two. The library never
        reconnects: subscribe again.

        Stop the stream with ``close()``, from any thread, or by leaving the ``with`` block that
        holds it. Closing the client, or leaving its ``with`` block, stops it the same way, also
        when you passed ``http_client``; closing that ``http_client`` yourself, without the
        client's ``close()``, is outside the library's control and can leave a read blocked. A
        ``for`` loop left with ``break`` or an exception doesn't close it, and a stream left
        open, with its client, keeps the process from exiting.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            The open stream.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``input_symbols`` or an item of it isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma, or the set is
                empty.
            UnknownQuoteSymbolsError: Robinhood doesn't know one or more of the symbols;
                nothing is subscribed, not even the known ones.
            IncompleteResponseError: The lookup or the stream token read lacks a field.
            UnreadableFieldError: The stream token's answer holds a value the library can't
                read.
            UnexpectedResponseError: The lookup's answer has no ``results`` list or doesn't
                match the symbols one to one, or the stream's address answered a success
                status but opened no stream.
            RequestFailedError: A request or the stream's opening failed, timed out or was
                refused; ``ConnectionFailedError`` when the client's close stopped the opening.
            QuoteStreamEndedError: Robinhood ended the stream, or refused a message or sent
                one the library can't read, before the subscription was sent.
        """
        owner = StreamOwner(self._state)
        subscription = owner.run(open_subscription(self._state, input_symbols, owner))
        return QuoteStream(self._state, subscription)


class AsyncMethods(AsyncCore):
    """The streaming methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def stream_quotes(self, input_symbols: Symbols) -> AsyncQuoteStream:
        """Subscribe to quote updates for a set of stock symbols, and return the stream.

        The call looks the symbols up, opens one connection to Robinhood's quote stream and
        subscribes every symbol, trimmed, upper-cased and once each; it returns without waiting
        for an update. The connection uses the client's proxy, as its other calls do.

        Awaiting the call gives an ``AsyncQuoteStream``: ``async for`` gives one
        ``StockQuoteUpdate`` per update, in the order they arrive. Every wait (the lookup, the
        opening, each update and the close) is awaited, so other tasks keep running.

        An update holds only what its message carries: a field it doesn't carry reads ``None``,
        and nothing is merged from an earlier update. An event Robinhood sends under another
        spelling of a symbol, such as ``BRK/B`` for ``BRK.B``, is dropped, so that symbol gives
        no update. The Limitations page lists what isn't known about Robinhood's stream.

        A quiet market isn't an error. The library keeps the connection alive only while the
        loop waits for the next update, so a loop that spends a minute or more on one update
        may find that Robinhood ended the stream.

        The loop ends normally only after the stream is stopped. Every other end closes the
        connection and raises from the loop: ``QuoteStreamEndedError`` when Robinhood ends the
        stream, refuses a message or sends one the library can't read, or when the connection
        is lost or the session ends it; ``QuoteStreamTimeoutError`` when no message of any kind
        arrives for 150 seconds on the client's clock, wall time by default, so a forward clock
        step of that much, as after the computer sleeps, raises it too; ``UnreadableFieldError``
        for an update with a field the library can't read, losing the other updates of its
        message. ``except QuoteStreamError`` catches the first two. The library never
        reconnects: subscribe again.

        Stop the stream with ``aclose()``, from any task, or by leaving the ``async with`` block
        that holds it; cancelling the task awaiting the next update also closes it, and the
        cancellation propagates. Closing the client, or leaving its ``async with`` block, stops
        it the same way, also when you passed ``http_client``; closing that ``http_client``
        yourself, without the client's ``close()``, is outside the library's control and cuts
        the connection, so the stream raises ``QuoteStreamEndedError``. An ``async for`` loop
        left early doesn't close it.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            The open stream.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``input_symbols`` or an item of it isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma, or the set is
                empty.
            UnknownQuoteSymbolsError: Robinhood doesn't know one or more of the symbols;
                nothing is subscribed, not even the known ones.
            IncompleteResponseError: The lookup or the stream token read lacks a field.
            UnreadableFieldError: The stream token's answer holds a value the library can't
                read.
            UnexpectedResponseError: The lookup's answer has no ``results`` list or doesn't
                match the symbols one to one, or the stream's address answered a success
                status but opened no stream.
            RequestFailedError: A request or the stream's opening failed, timed out or was
                refused; ``ConnectionFailedError`` when the client's close stopped the opening.
            QuoteStreamEndedError: Robinhood ended the stream, or refused a message or sent
                one the library can't read, before the subscription was sent.
        """
        owner = StreamOwner(self._state)
        subscription = await owner.arun(open_subscription(self._state, input_symbols, owner))
        return AsyncQuoteStream(self._state, subscription)
