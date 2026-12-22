"""The lookup methods of ``Client`` and ``AsyncClient``, each a thin pair over one routine."""

from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._market_data._lookups.instruments import (
    instrument_by_url,
    instruments_by_symbols,
    name_by_symbol,
    name_by_url,
    search_instruments,
    symbol_by_url,
)
from greenrobin_stocks._market_data._lookups.models import Pricebook, StockInstrument, StockQuote
from greenrobin_stocks._market_data._lookups.quotes import (
    latest_prices,
    pricebook_by_id,
    pricebook_by_symbol,
    quotes_for_symbols,
    stock_quote_by_id,
    stock_quote_by_symbol,
)
from greenrobin_stocks._market_data._shared import NoPrice, PriceType, Symbols, UnknownSymbol


class SyncMethods(SyncCore):
    """The instrument and quote lookups on ``Client``."""

    def get_instruments_by_symbols(
        self, input_symbols: Symbols
    ) -> list[StockInstrument | UnknownSymbol]:
        """Read the instrument of each symbol, with ``?symbols=`` requests of a few symbols each.

        Each symbol is trimmed and upper-cased, and sent once. The symbols go out in
        ``instruments/?symbols=`` requests of a few symbols each, one after another, and none
        follows a request that fails. Nothing is remembered: every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            One entry per distinct symbol, in the order first asked: its instrument, or
            ``UnknownSymbol`` when Robinhood doesn't know it. ``[]`` for no symbols.

        Raises:
            TypeError: ``input_symbols`` or an item of it isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            UnexpectedResponseError: An answer isn't an object or has no ``results`` list,
                has a ``next`` link, holds more items than its request's symbols, an item
                that isn't an object, or one naming a symbol its request didn't send or one
                already named; its ``body`` is that answer.
            RequestFailedError: Any other request failure, a 400 with another body included.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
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
            TypeError: ``url`` isn't a ``str``.
            ValueError: ``url`` doesn't parse, isn't ``https`` on a Robinhood host, has no
                ``/instruments/<id>/`` path, or has a query, fragment, user name or password.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for
                an instrument it doesn't know; ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(instrument_by_url(self._state, url))

    def get_name_by_symbol(self, symbol: str) -> str:
        """Read a stock's name from its symbol, with one request.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            The instrument's ``simple_name``, or its ``name`` when it has no simple name.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has neither name.
            UnexpectedResponseError: The instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(name_by_symbol(self._state, symbol))

    def get_name_by_url(self, url: str) -> str:
        """Read a stock's name from its instrument URL, with one request.

        Args:
            url: An ``https`` instrument URL on a Robinhood host.

        Returns:
            The instrument's ``simple_name``, or its ``name`` when it has no simple name.

        Raises:
            TypeError: ``url`` isn't a ``str``.
            ValueError: ``url`` doesn't parse, isn't ``https`` on a Robinhood host, has no
                ``/instruments/<id>/`` path, or has a query, fragment, user name or password.
            IncompleteResponseError: The instrument has neither name.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for
                an instrument it doesn't know; ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(name_by_url(self._state, url))

    def get_symbol_by_url(self, url: str) -> str:
        """Read a stock's symbol from its instrument URL, with one request.

        Args:
            url: An ``https`` instrument URL on a Robinhood host.

        Returns:
            The instrument's ticker.

        Raises:
            TypeError: ``url`` isn't a ``str``.
            ValueError: ``url`` doesn't parse, isn't ``https`` on a Robinhood host, has no
                ``/instruments/<id>/`` path, or has a query, fragment, user name or password.
            IncompleteResponseError: The instrument has no symbol.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for
                an instrument it doesn't know; ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(symbol_by_url(self._state, url))

    def find_instrument_data(self, query: str) -> list[StockInstrument]:
        """Search instruments by keyword, reading every page of results.

        Args:
            query: The keyword, such as part of a ticker or a company name; trimmed
                before it is sent.

        Returns:
            Every matching instrument, in Robinhood's order; ``[]`` when none matches.

        Raises:
            TypeError: ``query`` isn't a ``str``.
            ValueError: ``query`` is empty after trimming.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(search_instruments(self._state, query))

    def get_quotes(self, input_symbols: Symbols) -> list[StockQuote | UnknownSymbol]:
        """Read the quotes of several symbols, with one request per 500 symbols.

        Each symbol is trimmed and upper-cased, and sent once. Nothing is remembered: every
        call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            One entry per distinct symbol, in the order first asked: its quote, or
            ``UnknownSymbol`` when Robinhood has no quote for it (inactive or unknown).
            ``[]`` for no symbols.

        Raises:
            TypeError: ``input_symbols`` or an item of it isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            UnexpectedResponseError: A request's quotes don't match its symbols one to one.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(quotes_for_symbols(self._state, input_symbols))

    def get_stock_quote_by_id(self, stock_id: str) -> StockQuote:
        """Read one stock's quote by its instrument id, with one request.

        Args:
            stock_id: The instrument id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The quote.

        Raises:
            TypeError: ``stock_id`` isn't a ``str``.
            ValueError: ``stock_id`` isn't an instrument id.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for
                an id it doesn't know; ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(stock_quote_by_id(self._state, stock_id))

    def get_stock_quote_by_symbol(self, symbol: str) -> StockQuote:
        """Read one stock's quote by its symbol, with two requests.

        The first reads the symbol's instrument id, the second the quote by that id.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            The quote.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: The instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestRefusedError: Robinhood answered either request with an error status;
                ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(stock_quote_by_symbol(self._state, symbol))

    def get_pricebook_by_id(self, stock_id: str) -> Pricebook:
        """Read one stock's pricebook (Level II market data) by its instrument id, with one request.

        Args:
            stock_id: The instrument id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The pricebook.

        Raises:
            TypeError: ``stock_id`` isn't a ``str``.
            ValueError: ``stock_id`` isn't an instrument id.
            RequestRefusedError: Robinhood answered with an error status, such as when it
                refuses this account the pricebook; ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(pricebook_by_id(self._state, stock_id))

    def get_pricebook_by_symbol(self, symbol: str) -> Pricebook:
        """Read one stock's pricebook (Level II market data) by its symbol, with two requests.

        The first reads the symbol's instrument id, the second the pricebook by that id.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            The pricebook.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: The instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestRefusedError: Robinhood answered either request with an error status,
                such as when it refuses this account the pricebook.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(pricebook_by_symbol(self._state, symbol))

    def get_latest_price(
        self,
        input_symbols: Symbols,
        *,
        price_type: PriceType | None = None,
        include_extended_hours: bool = True,
    ) -> list[Decimal | UnknownSymbol | NoPrice]:
        """Read the latest price of several symbols, with one quotes request per 500 symbols.

        By default each price is a last trade price: ``last_non_reg_trade_price`` when the
        quote's times show it is later than ``last_trade_price``, else ``last_trade_price``;
        with no ``last_trade_price``, ``last_non_reg_trade_price``, with or without a time;
        and only when the quote has neither, ``last_extended_hours_trade_price``, which carries
        no time. With ``include_extended_hours=False`` it is ``last_trade_price``; with
        ``price_type`` it is that price. A symbol whose quote has
        no value for that price gets a ``NoPrice`` entry, and the others keep their prices.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            price_type: ``"ask_price"`` or ``"bid_price"`` for that price, whatever
                ``include_extended_hours`` says; ``None`` for the last trade.
            include_extended_hours: Whether a trade outside regular hours counts.

        Returns:
            One entry per distinct symbol, in the order first asked: its price,
            ``UnknownSymbol`` when Robinhood has no quote for it, or ``NoPrice`` when its
            quote has no value for the price read. ``[]`` for no symbols.

        Raises:
            ValueError: ``price_type`` is a ``str`` other than the values accepted, or a
                symbol is empty after trimming or holds a comma.
            TypeError: ``input_symbols`` or an item of it isn't a ``str``, ``price_type``
                is neither ``None`` nor a ``str``, or ``include_extended_hours`` isn't a
                ``bool`` (``0`` and ``1`` included).
            UnexpectedResponseError: A request's quotes don't match its symbols one to one.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(
            latest_prices(
                self._state,
                input_symbols,
                price_type=price_type,
                include_extended_hours=include_extended_hours,
            )
        )


class AsyncMethods(AsyncCore):
    """The instrument and quote lookups on ``AsyncClient``, as coroutines."""

    async def get_instruments_by_symbols(
        self, input_symbols: Symbols
    ) -> list[StockInstrument | UnknownSymbol]:
        """Read the instrument of each symbol, with ``?symbols=`` requests of a few symbols each.

        Each symbol is trimmed and upper-cased, and sent once. The symbols go out in
        ``instruments/?symbols=`` requests of a few symbols each, one after another, and none
        follows a request that fails. Nothing is remembered: every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            One entry per distinct symbol, in the order first asked: its instrument, or
            ``UnknownSymbol`` when Robinhood doesn't know it. ``[]`` for no symbols.

        Raises:
            TypeError: ``input_symbols`` or an item of it isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            UnexpectedResponseError: An answer isn't an object or has no ``results`` list,
                has a ``next`` link, holds more items than its request's symbols, an item
                that isn't an object, or one naming a symbol its request didn't send or one
                already named; its ``body`` is that answer.
            RequestFailedError: Any other request failure, a 400 with another body included.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(instruments_by_symbols(self._state, input_symbols))

    async def get_instrument_by_url(self, url: str) -> StockInstrument:
        """Read the instrument at an instrument URL, with one request.

        Args:
            url: An ``https`` instrument URL on a Robinhood host, such as a record's
                ``instrument`` link.

        Returns:
            The instrument.

        Raises:
            TypeError: ``url`` isn't a ``str``.
            ValueError: ``url`` doesn't parse, isn't ``https`` on a Robinhood host, has no
                ``/instruments/<id>/`` path, or has a query, fragment, user name or password.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for
                an instrument it doesn't know; ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(instrument_by_url(self._state, url))

    async def get_name_by_symbol(self, symbol: str) -> str:
        """Read a stock's name from its symbol, with one request.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            The instrument's ``simple_name``, or its ``name`` when it has no simple name.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has neither name.
            UnexpectedResponseError: The instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(name_by_symbol(self._state, symbol))

    async def get_name_by_url(self, url: str) -> str:
        """Read a stock's name from its instrument URL, with one request.

        Args:
            url: An ``https`` instrument URL on a Robinhood host.

        Returns:
            The instrument's ``simple_name``, or its ``name`` when it has no simple name.

        Raises:
            TypeError: ``url`` isn't a ``str``.
            ValueError: ``url`` doesn't parse, isn't ``https`` on a Robinhood host, has no
                ``/instruments/<id>/`` path, or has a query, fragment, user name or password.
            IncompleteResponseError: The instrument has neither name.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for
                an instrument it doesn't know; ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(name_by_url(self._state, url))

    async def get_symbol_by_url(self, url: str) -> str:
        """Read a stock's symbol from its instrument URL, with one request.

        Args:
            url: An ``https`` instrument URL on a Robinhood host.

        Returns:
            The instrument's ticker.

        Raises:
            TypeError: ``url`` isn't a ``str``.
            ValueError: ``url`` doesn't parse, isn't ``https`` on a Robinhood host, has no
                ``/instruments/<id>/`` path, or has a query, fragment, user name or password.
            IncompleteResponseError: The instrument has no symbol.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for
                an instrument it doesn't know; ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(symbol_by_url(self._state, url))

    async def find_instrument_data(self, query: str) -> list[StockInstrument]:
        """Search instruments by keyword, reading every page of results.

        Args:
            query: The keyword, such as part of a ticker or a company name; trimmed
                before it is sent.

        Returns:
            Every matching instrument, in Robinhood's order; ``[]`` when none matches.

        Raises:
            TypeError: ``query`` isn't a ``str``.
            ValueError: ``query`` is empty after trimming.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(search_instruments(self._state, query))

    async def get_quotes(self, input_symbols: Symbols) -> list[StockQuote | UnknownSymbol]:
        """Read the quotes of several symbols, with one request per 500 symbols.

        Each symbol is trimmed and upper-cased, and sent once. Nothing is remembered: every
        call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            One entry per distinct symbol, in the order first asked: its quote, or
            ``UnknownSymbol`` when Robinhood has no quote for it (inactive or unknown).
            ``[]`` for no symbols.

        Raises:
            TypeError: ``input_symbols`` or an item of it isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            UnexpectedResponseError: A request's quotes don't match its symbols one to one.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(quotes_for_symbols(self._state, input_symbols))

    async def get_stock_quote_by_id(self, stock_id: str) -> StockQuote:
        """Read one stock's quote by its instrument id, with one request.

        Args:
            stock_id: The instrument id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The quote.

        Raises:
            TypeError: ``stock_id`` isn't a ``str``.
            ValueError: ``stock_id`` isn't an instrument id.
            RequestRefusedError: Robinhood answered with an error status, such as 404 for
                an id it doesn't know; ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(stock_quote_by_id(self._state, stock_id))

    async def get_stock_quote_by_symbol(self, symbol: str) -> StockQuote:
        """Read one stock's quote by its symbol, with two requests.

        The first reads the symbol's instrument id, the second the quote by that id.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            The quote.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: The instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestRefusedError: Robinhood answered either request with an error status;
                ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(stock_quote_by_symbol(self._state, symbol))

    async def get_pricebook_by_id(self, stock_id: str) -> Pricebook:
        """Read one stock's pricebook (Level II market data) by its instrument id, with one request.

        Args:
            stock_id: The instrument id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The pricebook.

        Raises:
            TypeError: ``stock_id`` isn't a ``str``.
            ValueError: ``stock_id`` isn't an instrument id.
            RequestRefusedError: Robinhood answered with an error status, such as when it
                refuses this account the pricebook; ``status`` and ``body`` hold its answer.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(pricebook_by_id(self._state, stock_id))

    async def get_pricebook_by_symbol(self, symbol: str) -> Pricebook:
        """Read one stock's pricebook (Level II market data) by its symbol, with two requests.

        The first reads the symbol's instrument id, the second the pricebook by that id.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            The pricebook.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: The instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestRefusedError: Robinhood answered either request with an error status,
                such as when it refuses this account the pricebook.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(pricebook_by_symbol(self._state, symbol))

    async def get_latest_price(
        self,
        input_symbols: Symbols,
        *,
        price_type: PriceType | None = None,
        include_extended_hours: bool = True,
    ) -> list[Decimal | UnknownSymbol | NoPrice]:
        """Read the latest price of several symbols, with one quotes request per 500 symbols.

        By default each price is a last trade price: ``last_non_reg_trade_price`` when the
        quote's times show it is later than ``last_trade_price``, else ``last_trade_price``;
        with no ``last_trade_price``, ``last_non_reg_trade_price``, with or without a time;
        and only when the quote has neither, ``last_extended_hours_trade_price``, which carries
        no time. With ``include_extended_hours=False`` it is ``last_trade_price``; with
        ``price_type`` it is that price. A symbol whose quote has
        no value for that price gets a ``NoPrice`` entry, and the others keep their prices.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            price_type: ``"ask_price"`` or ``"bid_price"`` for that price, whatever
                ``include_extended_hours`` says; ``None`` for the last trade.
            include_extended_hours: Whether a trade outside regular hours counts.

        Returns:
            One entry per distinct symbol, in the order first asked: its price,
            ``UnknownSymbol`` when Robinhood has no quote for it, or ``NoPrice`` when its
            quote has no value for the price read. ``[]`` for no symbols.

        Raises:
            ValueError: ``price_type`` is a ``str`` other than the values accepted, or a
                symbol is empty after trimming or holds a comma.
            TypeError: ``input_symbols`` or an item of it isn't a ``str``, ``price_type``
                is neither ``None`` nor a ``str``, or ``include_extended_hours`` isn't a
                ``bool`` (``0`` and ``1`` included).
            UnexpectedResponseError: A request's quotes don't match its symbols one to one.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(
            latest_prices(
                self._state,
                input_symbols,
                price_type=price_type,
                include_extended_hours=include_extended_hours,
            )
        )
