"""The company-data methods of ``Client`` and ``AsyncClient``, each a thin pair over one routine."""

from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._market_data._company.arguments import Bounds, Interval, Span
from greenrobin_stocks._market_data._company.fundamentals import fundamentals_for_symbols
from greenrobin_stocks._market_data._company.historicals import stock_historicals
from greenrobin_stocks._market_data._company.models import (
    Earnings,
    Fundamentals,
    NewsArticle,
    OptionEvent,
    RatingOverview,
    Split,
    StockHistoricalSeries,
)
from greenrobin_stocks._market_data._company.reads import earnings, events, news, ratings, splits
from greenrobin_stocks._market_data._lookups import Symbols, UnknownSymbol


class SyncMethods(SyncCore):
    """The company-data methods on ``Client``."""

    def get_fundamentals(self, input_symbols: Symbols) -> list[Fundamentals | UnknownSymbol]:
        """Read the fundamentals of several symbols, with two requests for up to 100 of them.

        One quotes request per 500 symbols reads each symbol's instrument; one fundamentals
        request per 100 known instruments then reads their fundamentals, matched to them by
        instrument. The requests go out one after another. Each symbol is trimmed and
        upper-cased, and asked once, and each instrument is sent once. Nothing is remembered.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            One entry per distinct symbol, in the order first asked: its fundamentals, or
            ``UnknownSymbol`` when Robinhood doesn't know it or reports it inactive. Symbols
            Robinhood quotes under one instrument each get that instrument's entry, under
            their own symbol. ``[]`` for no symbols.

        Raises:
            TypeError: ``input_symbols`` or an item of it isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            IncompleteResponseError: A symbol's quote has no instrument or instrument id.
            UnexpectedResponseError: An answer doesn't match its request's symbols one to one.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(fundamentals_for_symbols(self._state, input_symbols))

    def get_stock_historicals(
        self,
        input_symbols: Symbols,
        *,
        interval: Interval = "hour",
        span: Span = "week",
        bounds: Bounds = "regular",
    ) -> list[StockHistoricalSeries | UnknownSymbol]:
        """Read the price history of several symbols, with one request per 75 symbols.

        The requests go out one after another. After the last, the symbols whose entries
        have no bars, from every request, are looked up with one quotes request per 500 of
        them, to tell a symbol Robinhood doesn't know from a stock with no trade in the span.
        Each symbol is trimmed and upper-cased, and asked once.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            interval: The length of each bar: ``"5minute"``, ``"10minute"``, ``"hour"``,
                ``"day"`` or ``"week"``.
            span: The period the bars cover: ``"day"``, ``"week"``, ``"month"``,
                ``"3month"``, ``"year"`` or ``"5year"``.
            bounds: The trading hours: ``"regular"``, or ``"extended"`` or ``"trading"``
                with ``span="day"``.

        Returns:
            One entry per distinct symbol, in the order first asked: its series of bars,
            or ``UnknownSymbol`` when Robinhood doesn't know it. ``[]`` for no symbols.

        Raises:
            TypeError: ``input_symbols`` or an item of it isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma, an option isn't one
                of its values, or ``bounds`` needs ``span="day"``.
            UnexpectedResponseError: An answer doesn't match its request's symbols one to one.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(
            stock_historicals(
                self._state, input_symbols, interval=interval, span=span, bounds=bounds
            )
        )

    def get_ratings(self, symbol: str) -> RatingOverview:
        """Read a stock's analyst ratings, with two requests: its instrument, then its ratings.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            The ratings' summary and each rating.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: The instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(ratings(self._state, symbol))

    def get_events(self, symbol: str) -> list[OptionEvent]:
        """Read the events on the account's option positions of a stock, every page of them.

        The stock's instrument is read first, with one request.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            Every event; ``[]`` when there is none.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(events(self._state, symbol))

    def get_earnings(self, symbol: str) -> list[Earnings]:
        """Read a stock's earnings by quarter, every page of them.

        An empty answer costs one more request, to tell a symbol Robinhood doesn't know
        from a stock with no earnings.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            Each quarter's earnings; ``[]`` for a stock with none.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(earnings(self._state, symbol))

    def get_news(self, symbol: str) -> list[NewsArticle]:
        """Read the news about a stock, every page of it.

        An empty answer costs one more request, to tell a symbol Robinhood doesn't know
        from a stock with no news.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            Every article; ``[]`` for a stock with none.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming, holds a comma, or is ``.`` or
                ``..``.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(news(self._state, symbol))

    def get_splits(self, symbol: str) -> list[Split]:
        """Read a stock's splits, every page of them.

        The stock's instrument is read first, with one request.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            Every split; ``[]`` when there is none.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(splits(self._state, symbol))


class AsyncMethods(AsyncCore):
    """The company-data methods on ``AsyncClient``, as coroutines."""

    async def get_fundamentals(self, input_symbols: Symbols) -> list[Fundamentals | UnknownSymbol]:
        """Read the fundamentals of several symbols, with two requests for up to 100 of them.

        One quotes request per 500 symbols reads each symbol's instrument; one fundamentals
        request per 100 known instruments then reads their fundamentals, matched to them by
        instrument. The requests go out one after another. Each symbol is trimmed and
        upper-cased, and asked once, and each instrument is sent once. Nothing is remembered.

        Args:
            input_symbols: One ticker, or an iterable of tickers.

        Returns:
            One entry per distinct symbol, in the order first asked: its fundamentals, or
            ``UnknownSymbol`` when Robinhood doesn't know it or reports it inactive. Symbols
            Robinhood quotes under one instrument each get that instrument's entry, under
            their own symbol. ``[]`` for no symbols.

        Raises:
            TypeError: ``input_symbols`` or an item of it isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma.
            IncompleteResponseError: A symbol's quote has no instrument or instrument id.
            UnexpectedResponseError: An answer doesn't match its request's symbols one to one.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(fundamentals_for_symbols(self._state, input_symbols))

    async def get_stock_historicals(
        self,
        input_symbols: Symbols,
        *,
        interval: Interval = "hour",
        span: Span = "week",
        bounds: Bounds = "regular",
    ) -> list[StockHistoricalSeries | UnknownSymbol]:
        """Read the price history of several symbols, with one request per 75 symbols.

        The requests go out one after another. After the last, the symbols whose entries
        have no bars, from every request, are looked up with one quotes request per 500 of
        them, to tell a symbol Robinhood doesn't know from a stock with no trade in the span.
        Each symbol is trimmed and upper-cased, and asked once.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            interval: The length of each bar: ``"5minute"``, ``"10minute"``, ``"hour"``,
                ``"day"`` or ``"week"``.
            span: The period the bars cover: ``"day"``, ``"week"``, ``"month"``,
                ``"3month"``, ``"year"`` or ``"5year"``.
            bounds: The trading hours: ``"regular"``, or ``"extended"`` or ``"trading"``
                with ``span="day"``.

        Returns:
            One entry per distinct symbol, in the order first asked: its series of bars,
            or ``UnknownSymbol`` when Robinhood doesn't know it. ``[]`` for no symbols.

        Raises:
            TypeError: ``input_symbols`` or an item of it isn't a ``str``.
            ValueError: A symbol is empty after trimming or holds a comma, an option isn't one
                of its values, or ``bounds`` needs ``span="day"``.
            UnexpectedResponseError: An answer doesn't match its request's symbols one to one.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(
            stock_historicals(
                self._state, input_symbols, interval=interval, span=span, bounds=bounds
            )
        )

    async def get_ratings(self, symbol: str) -> RatingOverview:
        """Read a stock's analyst ratings, with two requests: its instrument, then its ratings.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            The ratings' summary and each rating.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: The instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(ratings(self._state, symbol))

    async def get_events(self, symbol: str) -> list[OptionEvent]:
        """Read the events on the account's option positions of a stock, every page of them.

        The stock's instrument is read first, with one request.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            Every event; ``[]`` when there is none.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(events(self._state, symbol))

    async def get_earnings(self, symbol: str) -> list[Earnings]:
        """Read a stock's earnings by quarter, every page of them.

        An empty answer costs one more request, to tell a symbol Robinhood doesn't know
        from a stock with no earnings.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            Each quarter's earnings; ``[]`` for a stock with none.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(earnings(self._state, symbol))

    async def get_news(self, symbol: str) -> list[NewsArticle]:
        """Read the news about a stock, every page of it.

        An empty answer costs one more request, to tell a symbol Robinhood doesn't know
        from a stock with no news.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            Every article; ``[]`` for a stock with none.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming, holds a comma, or is ``.`` or
                ``..``.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(news(self._state, symbol))

    async def get_splits(self, symbol: str) -> list[Split]:
        """Read a stock's splits, every page of them.

        The stock's instrument is read first, with one request.

        Args:
            symbol: The ticker; trimmed and upper-cased before it is sent.

        Returns:
            Every split; ``[]`` when there is none.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            IncompleteResponseError: The instrument has no id.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results``
                list, more than one instrument, or a result that isn't an object.
            RequestFailedError: A request failed.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(splits(self._state, symbol))
