"""The option market-data and finder methods of ``Client`` and ``AsyncClient``.

Each is a thin pair over one routine, so the two clients can't differ, and each needs a
logged-in client.
"""

import datetime
from decimal import Decimal
from typing import Unpack

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._market_data import Symbols, UnknownSymbol
from greenrobin_stocks._options._quotes.finders import (
    options_by_expiration,
    options_by_expiration_and_strike,
    options_by_strike,
)
from greenrobin_stocks._options._quotes.market_data import (
    market_data_by_id,
    market_data_for_contract,
)
from greenrobin_stocks._options._quotes.models import OptionQuote, QuotedOption
from greenrobin_stocks._options._quotes.profitability import (
    ProfitabilityKeywords,
    options_by_profitability,
)


class SyncMethods(SyncCore):
    """The option market data and finders on ``Client``."""

    @requires_login
    def get_option_market_data_by_id(self, option_id: str) -> OptionQuote:
        """Read one option's market data by its id, with one request.

        The request names the option by the instrument URL built from the id, so no option
        record is read first. Nothing is remembered: every call asks Robinhood.

        Args:
            option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The option's market data.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``option_id`` isn't a ``str``; nothing is sent.
            ValueError: ``option_id`` isn't an id; nothing is sent.
            OptionNotFoundError: Robinhood has no market data for the option.
            UnexpectedResponseError: The answer isn't an object with a ``results`` list,
                or holds two entries for the option.
            UnreadableFieldError: The market data can't be read.
            RequestFailedError: The request failed.
        """
        return self._run(market_data_by_id(self._state, option_id))

    @requires_login
    def get_option_market_data(
        self,
        input_symbols: Symbols,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        option_type: str,
    ) -> list[OptionQuote | UnknownSymbol]:
        """Read the market data of one contract on each ticker.

        Each ticker's option is looked up as ``get_option_instrument_data`` does, then the
        market data of every option found is read in batches, several options per request,
        one batch after another. Each ticker is trimmed, upper-cased and asked once.
        Nothing is remembered: every call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too, beside stock tickers, each looked up
        on every chain its index record lists; a contract two of those chains list raises
        ``AmbiguousOptionError`` naming both candidates.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
            option_type: ``"call"`` or ``"put"``, in any case.

        Returns:
            One quote per distinct ticker, in the order asked; an ``UnknownSymbol`` in the
            place of a ticker Robinhood doesn't know.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included; nothing is sent.
            ValueError: A blank ticker, a malformed date, a strike that isn't a finite
                number, or a type other than call or put; nothing is sent.
            NoTradableChainError: A ticker has no tradable chain; no market data is read.
            OptionNotFoundError: No option matches on a ticker, or Robinhood has no market
                data for an option found.
            AmbiguousOptionError: Several options match on a ticker, in one chain or in two;
                no market data is read.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An answer lacks a field the call needs.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed; no partial list is returned.
        """
        return self._run(
            market_data_for_contract(
                self._state, input_symbols, expiration_date, strike_price, option_type
            )
        )

    @requires_login
    def find_options_by_expiration(
        self,
        input_symbols: Symbols,
        expiration_date: str | datetime.date,
        *,
        option_type: str | None = None,
    ) -> list[QuotedOption | UnknownSymbol]:
        """Find each ticker's tradable options of one expiration date, with their market data.

        Each ticker's options are searched as ``find_tradable_options`` does; a result of
        another expiration date or type is left out, even when Robinhood's answer holds
        one. Then the market data of every option kept is read in batches, several options
        per request, one batch after another. Each ticker is trimmed, upper-cased and asked
        once. Nothing is remembered: every call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too, beside stock tickers: an index's
        options come from every chain its record lists, as ``find_tradable_options``
        lists them.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know; ``[]`` when none. An option
            Robinhood has no market data for yet comes with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date
                included; nothing is sent.
            ValueError: A blank ticker, a malformed date or a type other than call or
                put; nothing is sent.
            NoTradableChainError: A ticker has no tradable chain; no market data is read.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed; no partial list is returned.
        """
        return self._run(
            options_by_expiration(self._state, input_symbols, expiration_date, option_type)
        )

    @requires_login
    def find_options_by_strike(
        self,
        input_symbols: Symbols,
        strike_price: Decimal | str | int,
        *,
        option_type: str | None = None,
    ) -> list[QuotedOption | UnknownSymbol]:
        """Find each ticker's tradable options of one strike, with their market data.

        Each ticker's options are searched as ``find_tradable_options`` does, every
        expiration date kept; a result of another strike or type is left out, even when
        Robinhood's answer holds one. Then the market data of every option kept is read
        in batches, several options per request, one batch after another. Each ticker is
        trimmed, upper-cased and asked once. Nothing is remembered: every call asks
        Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too, beside stock tickers: an index's
        options come from every chain its record lists, as ``find_tradable_options``
        lists them.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know; ``[]`` when none. An option
            Robinhood has no market data for yet comes with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument of the wrong type, a ``float`` or ``bool`` strike
                included; nothing is sent.
            ValueError: A blank ticker, a strike that isn't a finite number or a type
                other than call or put; nothing is sent.
            NoTradableChainError: A ticker has no tradable chain; no market data is read.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed; no partial list is returned.
        """
        return self._run(options_by_strike(self._state, input_symbols, strike_price, option_type))

    @requires_login
    def find_options_by_expiration_and_strike(
        self,
        input_symbols: Symbols,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        *,
        option_type: str | None = None,
    ) -> list[QuotedOption | UnknownSymbol]:
        """Find each ticker's tradable options of one expiration date and strike, with market data.

        Each ticker's options are searched as ``find_tradable_options`` does; a result of
        another expiration date, strike or type is left out, even when Robinhood's answer
        holds one. Then the market data of every option kept is read in batches, several
        options per request, one batch after another. Each ticker is trimmed, upper-cased
        and asked once. Nothing is remembered: every call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too, beside stock tickers: an index's
        options come from every chain its record lists, as ``find_tradable_options``
        lists them.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know; ``[]`` when none. An option
            Robinhood has no market data for yet comes with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included; nothing is sent.
            ValueError: A blank ticker, a malformed date, a strike that isn't a finite
                number or a type other than call or put; nothing is sent.
            NoTradableChainError: A ticker has no tradable chain; no market data is read.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed; no partial list is returned.
        """
        return self._run(
            options_by_expiration_and_strike(
                self._state, input_symbols, expiration_date, strike_price, option_type
            )
        )

    @requires_login
    def find_options_by_specific_profitability(
        self, input_symbols: Symbols, **options: Unpack[ProfitabilityKeywords]
    ) -> list[QuotedOption | UnknownSymbol]:
        """Find each ticker's tradable options whose chance of profit lies in a range.

        Each ticker's options are searched as ``find_tradable_options`` does, with the
        filters given; a result that doesn't equal a filter given is left out, even when
        Robinhood's answer holds one. Then the market data of every option kept is read in
        batches, several options per request, one batch after another, and a result is
        kept when its chance of profit, compared as a ``Decimal``, lies between the floor
        and the ceiling, both included; one with no market data yet, or whose chance is
        absent, is left out. Each ticker is trimmed, upper-cased and asked once. Nothing is
        remembered: every call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too, beside stock tickers: an index's
        options come from every chain its record lists, as ``find_tradable_options``
        lists them.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            **options: Only these keywords, each optional; any other raises
                ``TypeError``, and a filter given as ``None`` is the same as one left out:

                - ``expiration_date``: only options expiring on this day, a
                  ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.
                - ``strike_price``: only options of this strike, a ``Decimal``, ``str`` or
                  ``int``.
                - ``option_type``: only ``"call"`` or only ``"put"`` options, in any case.
                - ``type_profit``: the chance compared, ``"chance_of_profit_short"``
                  (the default) or ``"chance_of_profit_long"``.
                - ``profit_floor``: the lowest chance kept, a ``Decimal``, ``str`` or
                  ``int``; ``0`` by default.
                - ``profit_ceiling``: the highest chance kept, a ``Decimal``, ``str`` or
                  ``int``; ``1`` by default.

        Returns:
            Each ticker's options kept, in search order, ticker by ticker; an
            ``UnknownSymbol`` in the place of a ticker Robinhood doesn't know; ``[]`` when
            none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A keyword the finder doesn't take, or an argument of the wrong
                type, a ``datetime`` expiration date or a ``float`` or ``bool`` strike or
                bound included; nothing is sent.
            ValueError: A blank ticker, a malformed date, a strike or bound that isn't a
                finite number, a floor above the ceiling, a type other than call or put, or
                another ``type_profit``; nothing is sent.
            NoTradableChainError: A ticker has no tradable chain; no market data is read.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed; no partial list is returned.
        """
        return self._run(options_by_profitability(self._state, input_symbols, options))


class AsyncMethods(AsyncCore):
    """The option market data and finders on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_option_market_data_by_id(self, option_id: str) -> OptionQuote:
        """Read one option's market data, as ``Client.get_option_market_data_by_id`` does.

        Args:
            option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The option's market data.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``option_id`` isn't a ``str``; nothing is sent.
            ValueError: ``option_id`` isn't an id; nothing is sent.
            OptionNotFoundError: Robinhood has no market data for the option.
            UnexpectedResponseError: The answer isn't an object with a ``results`` list,
                or holds two entries for the option.
            UnreadableFieldError: The market data can't be read.
            RequestFailedError: The request failed.
        """
        return await self._run(market_data_by_id(self._state, option_id))

    @requires_login
    async def get_option_market_data(
        self,
        input_symbols: Symbols,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        option_type: str,
    ) -> list[OptionQuote | UnknownSymbol]:
        """Read one contract's market data per ticker, as ``Client.get_option_market_data`` does.

        SPX, NDX, VIX, RUT and XSP are accepted too, beside stock tickers, each looked up
        on every chain its index record lists; a contract two of those chains list raises
        ``AmbiguousOptionError`` naming both candidates.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
            option_type: ``"call"`` or ``"put"``, in any case.

        Returns:
            One quote per distinct ticker, in the order asked; an ``UnknownSymbol`` in the
            place of a ticker Robinhood doesn't know.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included; nothing is sent.
            ValueError: A blank ticker, a malformed date, a strike that isn't a finite
                number, or a type other than call or put; nothing is sent.
            NoTradableChainError: A ticker has no tradable chain; no market data is read.
            OptionNotFoundError: No option matches on a ticker, or Robinhood has no market
                data for an option found.
            AmbiguousOptionError: Several options match on a ticker, in one chain or in two;
                no market data is read.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An answer lacks a field the call needs.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed; no partial list is returned.
        """
        return await self._run(
            market_data_for_contract(
                self._state, input_symbols, expiration_date, strike_price, option_type
            )
        )

    @requires_login
    async def find_options_by_expiration(
        self,
        input_symbols: Symbols,
        expiration_date: str | datetime.date,
        *,
        option_type: str | None = None,
    ) -> list[QuotedOption | UnknownSymbol]:
        """Find options of one expiration date, as ``Client.find_options_by_expiration`` does.

        SPX, NDX, VIX, RUT and XSP are accepted too, beside stock tickers: an index's
        options come from every chain its record lists, as ``find_tradable_options``
        lists them.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know; ``[]`` when none. An option
            Robinhood has no market data for yet comes with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date
                included; nothing is sent.
            ValueError: A blank ticker, a malformed date or a type other than call or
                put; nothing is sent.
            NoTradableChainError: A ticker has no tradable chain; no market data is read.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed; no partial list is returned.
        """
        return await self._run(
            options_by_expiration(self._state, input_symbols, expiration_date, option_type)
        )

    @requires_login
    async def find_options_by_strike(
        self,
        input_symbols: Symbols,
        strike_price: Decimal | str | int,
        *,
        option_type: str | None = None,
    ) -> list[QuotedOption | UnknownSymbol]:
        """Find options of one strike, as ``Client.find_options_by_strike`` does.

        SPX, NDX, VIX, RUT and XSP are accepted too, beside stock tickers: an index's
        options come from every chain its record lists, as ``find_tradable_options``
        lists them.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know; ``[]`` when none. An option
            Robinhood has no market data for yet comes with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument of the wrong type, a ``float`` or ``bool`` strike
                included; nothing is sent.
            ValueError: A blank ticker, a strike that isn't a finite number or a type
                other than call or put; nothing is sent.
            NoTradableChainError: A ticker has no tradable chain; no market data is read.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed; no partial list is returned.
        """
        return await self._run(
            options_by_strike(self._state, input_symbols, strike_price, option_type)
        )

    @requires_login
    async def find_options_by_expiration_and_strike(
        self,
        input_symbols: Symbols,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        *,
        option_type: str | None = None,
    ) -> list[QuotedOption | UnknownSymbol]:
        """Find options of one date and strike, as ``Client.find_options_by_expiration_and_strike``.

        SPX, NDX, VIX, RUT and XSP are accepted too, beside stock tickers: an index's
        options come from every chain its record lists, as ``find_tradable_options``
        lists them.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know; ``[]`` when none. An option
            Robinhood has no market data for yet comes with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included; nothing is sent.
            ValueError: A blank ticker, a malformed date, a strike that isn't a finite
                number or a type other than call or put; nothing is sent.
            NoTradableChainError: A ticker has no tradable chain; no market data is read.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed; no partial list is returned.
        """
        return await self._run(
            options_by_expiration_and_strike(
                self._state, input_symbols, expiration_date, strike_price, option_type
            )
        )

    @requires_login
    async def find_options_by_specific_profitability(
        self, input_symbols: Symbols, **options: Unpack[ProfitabilityKeywords]
    ) -> list[QuotedOption | UnknownSymbol]:
        """Find options by chance of profit, as ``Client.find_options_by_specific_profitability``.

        SPX, NDX, VIX, RUT and XSP are accepted too, beside stock tickers: an index's
        options come from every chain its record lists, as ``find_tradable_options``
        lists them.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            **options: Only these keywords, each optional; any other raises
                ``TypeError``, and a filter given as ``None`` is the same as one left out:

                - ``expiration_date``: only options expiring on this day, a
                  ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.
                - ``strike_price``: only options of this strike, a ``Decimal``, ``str`` or
                  ``int``.
                - ``option_type``: only ``"call"`` or only ``"put"`` options, in any case.
                - ``type_profit``: the chance compared, ``"chance_of_profit_short"``
                  (the default) or ``"chance_of_profit_long"``.
                - ``profit_floor``: the lowest chance kept, a ``Decimal``, ``str`` or
                  ``int``; ``0`` by default.
                - ``profit_ceiling``: the highest chance kept, a ``Decimal``, ``str`` or
                  ``int``; ``1`` by default.

        Returns:
            Each ticker's options kept, in search order, ticker by ticker; an
            ``UnknownSymbol`` in the place of a ticker Robinhood doesn't know; ``[]`` when
            none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: A keyword the finder doesn't take, or an argument of the wrong
                type, a ``datetime`` expiration date or a ``float`` or ``bool`` strike or
                bound included; nothing is sent.
            ValueError: A blank ticker, a malformed date, a strike or bound that isn't a
                finite number, a floor above the ceiling, a type other than call or put, or
                another ``type_profit``; nothing is sent.
            NoTradableChainError: A ticker has no tradable chain; no market data is read.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed; no partial list is returned.
        """
        return await self._run(options_by_profitability(self._state, input_symbols, options))
