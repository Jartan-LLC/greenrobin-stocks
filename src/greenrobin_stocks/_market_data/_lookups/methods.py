"""The lookup methods of ``Client`` and ``AsyncClient``, each a thin pair over one routine."""

from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._market_data._lookups.instruments import (
    instrument_by_url,
    instruments_by_symbols,
    name_by_symbol,
    name_by_url,
    search_instruments,
    symbol_by_url,
)
from greenrobin_stocks._market_data._lookups.models import StockInstrument
from greenrobin_stocks._market_data._lookups.vocabulary import Symbols, UnknownSymbol


class SyncMethods(SyncCore):
    """The instrument and quote lookups on ``Client``."""

    def get_instruments_by_symbols(
        self, input_symbols: Symbols
    ) -> list[StockInstrument | UnknownSymbol]:
        """Read the instrument of each symbol, with one request per distinct symbol.

        Each symbol is trimmed and upper-cased, and asked once. Nothing is remembered:
        every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            One entry per distinct symbol, in the order first asked: its instrument, or
            ``UnknownSymbol`` when Robinhood doesn't know it. ``[]`` for no symbols.

        Raises:
            TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
            ValueError: A symbol is empty after trimming; nothing is sent.
            IncompleteResponseError: An answer has no ``results`` list, or more than one
                instrument for a symbol.
            RequestFailedError: A request failed, for the whole call.
        """
        return self._run(instruments_by_symbols(self._state, input_symbols))

    def get_instrument_by_url(self, url: str) -> StockInstrument:
        """Read the instrument at an instrument URL, with one request.

        Args:
            url: An ``https`` instrument URL on a Robinhood host, such as a record's
                ``instrument`` link.

        Returns:
            The instrument.

        Raises:
            TypeError: ``url`` isn't a ``str``; nothing is sent.
            ValueError: ``url`` isn't an instrument URL on a Robinhood host; nothing is sent.
            RequestFailedError: The request failed, a 404 included.
        """
        return self._run(instrument_by_url(self._state, url))

    def get_name_by_symbol(self, symbol: str) -> str:
        """Read a stock's name from its symbol, with one request.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            The instrument's ``simple_name``, or its ``name`` when it has no simple name.

        Raises:
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty after trimming; nothing is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has neither name.
            RequestFailedError: The request failed.
        """
        return self._run(name_by_symbol(self._state, symbol))

    def get_name_by_url(self, url: str) -> str:
        """Read a stock's name from its instrument URL, with one request.

        Args:
            url: An ``https`` instrument URL on a Robinhood host.

        Returns:
            The instrument's ``simple_name``, or its ``name`` when it has no simple name.

        Raises:
            TypeError: ``url`` isn't a ``str``; nothing is sent.
            ValueError: ``url`` isn't an instrument URL on a Robinhood host; nothing is sent.
            IncompleteResponseError: The instrument has neither name.
            RequestFailedError: The request failed, a 404 included.
        """
        return self._run(name_by_url(self._state, url))

    def get_symbol_by_url(self, url: str) -> str:
        """Read a stock's symbol from its instrument URL, with one request.

        Args:
            url: An ``https`` instrument URL on a Robinhood host.

        Returns:
            The instrument's ticker.

        Raises:
            TypeError: ``url`` isn't a ``str``; nothing is sent.
            ValueError: ``url`` isn't an instrument URL on a Robinhood host; nothing is sent.
            IncompleteResponseError: The instrument has no symbol.
            RequestFailedError: The request failed, a 404 included.
        """
        return self._run(symbol_by_url(self._state, url))

    def find_instrument_data(self, query: str) -> list[StockInstrument]:
        """Search instruments by keyword, reading every page of results.

        Args:
            query: The keyword, such as part of a ticker or a company name.

        Returns:
            Every matching instrument, in Robinhood's order; ``[]`` when none matches.

        Raises:
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A page's request failed; no partial list is returned.
        """
        return self._run(search_instruments(self._state, query))


class AsyncMethods(AsyncCore):
    """The instrument and quote lookups on ``AsyncClient``, as coroutines."""

    async def get_instruments_by_symbols(
        self, input_symbols: Symbols
    ) -> list[StockInstrument | UnknownSymbol]:
        """Read the instrument of each symbol, as ``Client.get_instruments_by_symbols`` does.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            One entry per distinct symbol, in the order first asked: its instrument, or
            ``UnknownSymbol`` when Robinhood doesn't know it. ``[]`` for no symbols.

        Raises:
            TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
            ValueError: A symbol is empty after trimming; nothing is sent.
            IncompleteResponseError: An answer has no ``results`` list, or more than one
                instrument for a symbol.
            RequestFailedError: A request failed, for the whole call.
        """
        return await self._run(instruments_by_symbols(self._state, input_symbols))

    async def get_instrument_by_url(self, url: str) -> StockInstrument:
        """Read the instrument at an instrument URL, as ``Client.get_instrument_by_url`` does.

        Args:
            url: An ``https`` instrument URL on a Robinhood host.

        Returns:
            The instrument.

        Raises:
            TypeError: ``url`` isn't a ``str``; nothing is sent.
            ValueError: ``url`` isn't an instrument URL on a Robinhood host; nothing is sent.
            RequestFailedError: The request failed, a 404 included.
        """
        return await self._run(instrument_by_url(self._state, url))

    async def get_name_by_symbol(self, symbol: str) -> str:
        """Read a stock's name from its symbol, as ``Client.get_name_by_symbol`` does.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            The instrument's ``simple_name``, or its ``name`` when it has no simple name.

        Raises:
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty after trimming; nothing is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has neither name.
            RequestFailedError: The request failed.
        """
        return await self._run(name_by_symbol(self._state, symbol))

    async def get_name_by_url(self, url: str) -> str:
        """Read a stock's name from its instrument URL, as ``Client.get_name_by_url`` does.

        Args:
            url: An ``https`` instrument URL on a Robinhood host.

        Returns:
            The instrument's ``simple_name``, or its ``name`` when it has no simple name.

        Raises:
            TypeError: ``url`` isn't a ``str``; nothing is sent.
            ValueError: ``url`` isn't an instrument URL on a Robinhood host; nothing is sent.
            IncompleteResponseError: The instrument has neither name.
            RequestFailedError: The request failed, a 404 included.
        """
        return await self._run(name_by_url(self._state, url))

    async def get_symbol_by_url(self, url: str) -> str:
        """Read a stock's symbol from its instrument URL, as ``Client.get_symbol_by_url`` does.

        Args:
            url: An ``https`` instrument URL on a Robinhood host.

        Returns:
            The instrument's ticker.

        Raises:
            TypeError: ``url`` isn't a ``str``; nothing is sent.
            ValueError: ``url`` isn't an instrument URL on a Robinhood host; nothing is sent.
            IncompleteResponseError: The instrument has no symbol.
            RequestFailedError: The request failed, a 404 included.
        """
        return await self._run(symbol_by_url(self._state, url))

    async def find_instrument_data(self, query: str) -> list[StockInstrument]:
        """Search instruments by keyword, as ``Client.find_instrument_data`` does.

        Args:
            query: The keyword, such as part of a ticker or a company name.

        Returns:
            Every matching instrument, in Robinhood's order; ``[]`` when none matches.

        Raises:
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A page's request failed; no partial list is returned.
        """
        return await self._run(search_instruments(self._state, query))
