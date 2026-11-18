"""``stream_quotes`` on both clients: the opening run through the client, the stream wrapped."""

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._market_data import Symbols
from greenrobin_stocks._streaming.opening import open_subscription
from greenrobin_stocks._streaming.streams import AsyncQuoteStream, QuoteStream


class SyncMethods(SyncCore):
    """The streaming methods on ``Client``."""

    @requires_login
    def stream_quotes(self, input_symbols: Symbols) -> QuoteStream:
        """Subscribe to quote updates for a set of stock symbols, and return the stream.

        The call checks the symbols, looks them up with one quotes request, reads a stream
        token, opens one connection to Robinhood's quote stream and sends every symbol in
        one subscription; it returns without waiting for an update. There is no limit on
        how many symbols one subscription takes. Each symbol is trimmed and upper-cased,
        and subscribed once, in the order first asked.

        Iterating the stream gives one ``StockQuoteUpdate`` per update, for one symbol, in
        the order they arrive, blocking the calling thread while it waits. Each update
        holds only what its message carries: a field it doesn't carry reads ``None``, and
        nothing is merged from an earlier update.

        The library never reconnects or resubscribes: after a stream ends, subscribe again.

        Example:
            Subscribe, act on each update, and close the stream when the block ends::

                with client.stream_quotes(["AAPL", "MSFT"]) as stream:
                    for update in stream:
                        print(update.symbol, update.bid_price, update.ask_price)

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            The open stream.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
            ValueError: A symbol is empty after trimming, or the set is empty; nothing is
                sent.
            UnknownQuoteSymbolsError: Robinhood doesn't know one or more of the symbols;
                nothing is subscribed, not even the known ones.
            IncompleteResponseError: The lookup or the stream token read lacks a field.
            RequestFailedError: A request or the stream's opening failed, timed out or was
                refused.
        """
        return QuoteStream(self._state, self._run(open_subscription(self._state, input_symbols)))


class AsyncMethods(AsyncCore):
    """The streaming methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def stream_quotes(self, input_symbols: Symbols) -> AsyncQuoteStream:
        """Subscribe to quote updates, as ``Client.stream_quotes`` does, and return the stream.

        Awaiting the call gives an ``AsyncQuoteStream``: ``async for`` gives the same
        updates in the same order, and every wait (the lookup, the opening, each update and
        the close) is awaited, so other tasks keep running. There is no limit on how many
        symbols one subscription takes. Each update holds only what its message carries.
        The library never reconnects or resubscribes: after a stream ends, subscribe again.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            The open stream.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
            ValueError: A symbol is empty after trimming, or the set is empty; nothing is
                sent.
            UnknownQuoteSymbolsError: Robinhood doesn't know one or more of the symbols;
                nothing is subscribed, not even the known ones.
            IncompleteResponseError: The lookup or the stream token read lacks a field.
            RequestFailedError: A request or the stream's opening failed, timed out or was
                refused.
        """
        subscription = await self._run(open_subscription(self._state, input_symbols))
        return AsyncQuoteStream(self._state, subscription)
