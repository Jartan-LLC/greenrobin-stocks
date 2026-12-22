"""The option market-data and finder methods of ``Client`` and ``AsyncClient``.

Each is a thin pair over one routine, so the two clients can't differ, and each needs a
logged-in client.
"""

import datetime
from decimal import Decimal
from typing import Unpack

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._market_data import Symbols, UnknownSymbol
from greenrobin_stocks._options._lookups import OptionType
from greenrobin_stocks._options._quotes.finders import (
    options_by_expiration,
    options_by_expiration_and_strike,
    options_by_strike,
)
from greenrobin_stocks._options._quotes.market_data import (
    market_data_by_id,
    market_data_for_contract,
)
from greenrobin_stocks._options._quotes.models import NoTradableChain, OptionQuote, QuotedOption
from greenrobin_stocks._options._quotes.profitability import (
    ProfitabilityKeywords,
    options_by_profitability,
)


class SyncMethods(SyncCore):
    """The option market data and finders on ``Client``."""

    @requires_login
    def get_option_market_data_by_id(self, option_id: str) -> OptionQuote:
        """Read one option's market data by its id, with one request.

        Nothing is remembered: every call asks Robinhood.

        Args:
            option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The option's market data.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``option_id`` isn't a ``str``.
            ValueError: ``option_id`` isn't an id.
            OptionNotFoundError: Robinhood has no market data for the option.
            UnexpectedResponseError: The answer isn't an object with a ``results`` list,
                or holds two entries for the option.
            UnreadableFieldError: The market data can't be read.
            RequestFailedError: A request failed.
        """
        return self._run(market_data_by_id(self._state, option_id))

    @requires_login
    def get_option_market_data(
        self,
        input_symbols: Symbols,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        option_type: OptionType,
    ) -> list[OptionQuote | UnknownSymbol]:
        """Read the market data of one contract on each ticker.

        Each ticker's option is looked up as ``get_option_instrument_data`` looks it up; each
        ticker is trimmed, upper-cased and asked once. The indexes SPX, NDX, VIX, RUT and XSP
        are accepted too; a contract two of an index's chains list raises ``AmbiguousOptionError``.
        Nothing is remembered: every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int`` greater than zero.
            option_type: ``"call"`` or ``"put"``, in any case.

        Returns:
            One quote per distinct ticker, in the order asked; an ``UnknownSymbol`` in the
            place of a ticker Robinhood doesn't know.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included.
            ValueError: A blank ticker or one holding a comma, a malformed date, a strike that
                isn't a finite number, a ``strike_price`` at or below zero, or a type other
                than call or put.
            NoTradableChainError: A ticker has no tradable chain.
            OptionNotFoundError: No option matches on a ticker, or Robinhood has no market
                data for an option found.
            AmbiguousOptionError: Several options match on a ticker, in one chain or in two.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An answer lacks a field the call needs.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed.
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
        option_type: OptionType | None = None,
    ) -> list[QuotedOption | UnknownSymbol | NoTradableChain]:
        """Find each ticker's tradable options of one expiration date, with their market data.

        Each ticker's options are searched as ``find_tradable_options`` searches them, keeping
        only the expiration date and type asked; each ticker is trimmed, upper-cased and asked
        once. The indexes SPX, NDX, VIX, RUT and XSP are accepted too, with the options of every
        chain an index lists. Nothing is remembered: every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know, and a ``NoTradableChain`` in
            the place of one with no tradable option chain, for which no market data is
            read; ``[]`` when none. An option Robinhood has no market data for yet comes
            with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date included.
            ValueError: A blank ticker or one holding a comma, a malformed date or a type other
                than call or put.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed.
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
        option_type: OptionType | None = None,
    ) -> list[QuotedOption | UnknownSymbol | NoTradableChain]:
        """Find each ticker's tradable options of one strike, with their market data.

        Each ticker's options are searched as ``find_tradable_options`` searches them, keeping
        only the strike and type asked, every expiration date included; each ticker is
        trimmed, upper-cased and asked once. The indexes SPX, NDX, VIX, RUT and XSP are taken
        too, with the options of every chain an index lists. Nothing is remembered: every
        call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int`` greater than zero.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know, and a ``NoTradableChain`` in
            the place of one with no tradable option chain, for which no market data is
            read; ``[]`` when none. An option Robinhood has no market data for yet comes
            with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument of the wrong type, a ``float`` or ``bool`` strike included.
            ValueError: A blank ticker or one holding a comma, a strike that isn't a finite
                number, a ``strike_price`` at or below zero or a type other than call or put.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed.
        """
        return self._run(options_by_strike(self._state, input_symbols, strike_price, option_type))

    @requires_login
    def find_options_by_expiration_and_strike(
        self,
        input_symbols: Symbols,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        *,
        option_type: OptionType | None = None,
    ) -> list[QuotedOption | UnknownSymbol | NoTradableChain]:
        """Find each ticker's tradable options of one expiration date and strike, with market data.

        Each ticker's options are searched as ``find_tradable_options`` searches them, keeping
        only the expiration date, strike and type asked; each ticker is trimmed, upper-cased
        and asked once. The indexes SPX, NDX, VIX, RUT and XSP are accepted too, with the options
        of every chain an index lists. Nothing is remembered: every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int`` greater than zero.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know, and a ``NoTradableChain`` in
            the place of one with no tradable option chain, for which no market data is
            read; ``[]`` when none. An option Robinhood has no market data for yet comes
            with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included.
            ValueError: A blank ticker or one holding a comma, a malformed date, a strike that
                isn't a finite number, a ``strike_price`` at or below zero or a type other than
                call or put.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed.
        """
        return self._run(
            options_by_expiration_and_strike(
                self._state, input_symbols, expiration_date, strike_price, option_type
            )
        )

    @requires_login
    def find_options_by_specific_profitability(
        self, input_symbols: Symbols, **options: Unpack[ProfitabilityKeywords]
    ) -> list[QuotedOption | UnknownSymbol | NoTradableChain]:
        """Find each ticker's tradable options whose chance of profit lies in a range.

        Each ticker's options are searched as ``find_tradable_options`` searches them, keeping
        only those that equal the filters given and whose chance of profit lies between the
        floor and the ceiling, both included. An option with no market data yet, or no chance
        of profit, is left out. Each ticker is trimmed, upper-cased and asked once. The
        indexes SPX, NDX, VIX, RUT and XSP are accepted too, with the options of every chain an
        index lists. Nothing is remembered: every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            **options: Only these keywords, each optional; any other raises
                ``TypeError``, and a filter given as ``None`` is the same as one left out:

                - ``expiration_date``: only options expiring on this day, a
                  ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.
                - ``strike_price``: only options of this strike, a ``Decimal``, ``str`` or
                  ``int`` greater than zero.
                - ``option_type``: only ``"call"`` or only ``"put"`` options, in any case.
                - ``type_profit``: the chance compared, ``"chance_of_profit_short"``
                  (the default) or ``"chance_of_profit_long"``.
                - ``profit_floor``: the lowest chance kept, a fraction from 0 to 1 given
                  as a ``Decimal``, ``str`` or ``int``; ``0`` by default.
                - ``profit_ceiling``: the highest chance kept, a fraction from 0 to 1
                  given as a ``Decimal``, ``str`` or ``int``; ``1`` by default.

        Returns:
            Each ticker's options kept, in search order, ticker by ticker; an
            ``UnknownSymbol`` in the place of a ticker Robinhood doesn't know, and a
            ``NoTradableChain`` in the place of one with no tradable option chain, for
            which no market data is read; ``[]`` when none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: A keyword the finder doesn't take, or an argument of the wrong type, a
                ``datetime`` expiration date or a ``float`` or ``bool`` strike or bound
                included.
            ValueError: A blank ticker or one holding a comma, a malformed date, a strike or
                bound that isn't a finite number, a ``strike_price`` at or below zero, a bound
                that isn't from 0 to 1, a floor above the ceiling, a type other than call or
                put, or another ``type_profit``.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed.
        """
        return self._run(options_by_profitability(self._state, input_symbols, options))


class AsyncMethods(AsyncCore):
    """The option market data and finders on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_option_market_data_by_id(self, option_id: str) -> OptionQuote:
        """Read one option's market data by its id, with one request.

        Nothing is remembered: every call asks Robinhood.

        Args:
            option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The option's market data.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: ``option_id`` isn't a ``str``.
            ValueError: ``option_id`` isn't an id.
            OptionNotFoundError: Robinhood has no market data for the option.
            UnexpectedResponseError: The answer isn't an object with a ``results`` list,
                or holds two entries for the option.
            UnreadableFieldError: The market data can't be read.
            RequestFailedError: A request failed.
        """
        return await self._run(market_data_by_id(self._state, option_id))

    @requires_login
    async def get_option_market_data(
        self,
        input_symbols: Symbols,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        option_type: OptionType,
    ) -> list[OptionQuote | UnknownSymbol]:
        """Read the market data of one contract on each ticker.

        Each ticker's option is looked up as ``get_option_instrument_data`` looks it up; each
        ticker is trimmed, upper-cased and asked once. The indexes SPX, NDX, VIX, RUT and XSP
        are accepted too; a contract two of an index's chains list raises ``AmbiguousOptionError``.
        Nothing is remembered: every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int`` greater than zero.
            option_type: ``"call"`` or ``"put"``, in any case.

        Returns:
            One quote per distinct ticker, in the order asked; an ``UnknownSymbol`` in the
            place of a ticker Robinhood doesn't know.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included.
            ValueError: A blank ticker or one holding a comma, a malformed date, a strike that
                isn't a finite number, a ``strike_price`` at or below zero, or a type other
                than call or put.
            NoTradableChainError: A ticker has no tradable chain.
            OptionNotFoundError: No option matches on a ticker, or Robinhood has no market
                data for an option found.
            AmbiguousOptionError: Several options match on a ticker, in one chain or in two.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An answer lacks a field the call needs.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed.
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
        option_type: OptionType | None = None,
    ) -> list[QuotedOption | UnknownSymbol | NoTradableChain]:
        """Find each ticker's tradable options of one expiration date, with their market data.

        Each ticker's options are searched as ``find_tradable_options`` searches them, keeping
        only the expiration date and type asked; each ticker is trimmed, upper-cased and asked
        once. The indexes SPX, NDX, VIX, RUT and XSP are accepted too, with the options of every
        chain an index lists. Nothing is remembered: every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know, and a ``NoTradableChain`` in
            the place of one with no tradable option chain, for which no market data is
            read; ``[]`` when none. An option Robinhood has no market data for yet comes
            with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date included.
            ValueError: A blank ticker or one holding a comma, a malformed date or a type other
                than call or put.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed.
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
        option_type: OptionType | None = None,
    ) -> list[QuotedOption | UnknownSymbol | NoTradableChain]:
        """Find each ticker's tradable options of one strike, with their market data.

        Each ticker's options are searched as ``find_tradable_options`` searches them, keeping
        only the strike and type asked, every expiration date included; each ticker is
        trimmed, upper-cased and asked once. The indexes SPX, NDX, VIX, RUT and XSP are taken
        too, with the options of every chain an index lists. Nothing is remembered: every
        call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int`` greater than zero.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know, and a ``NoTradableChain`` in
            the place of one with no tradable option chain, for which no market data is
            read; ``[]`` when none. An option Robinhood has no market data for yet comes
            with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument of the wrong type, a ``float`` or ``bool`` strike included.
            ValueError: A blank ticker or one holding a comma, a strike that isn't a finite
                number, a ``strike_price`` at or below zero or a type other than call or put.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed.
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
        option_type: OptionType | None = None,
    ) -> list[QuotedOption | UnknownSymbol | NoTradableChain]:
        """Find each ticker's tradable options of one expiration date and strike, with market data.

        Each ticker's options are searched as ``find_tradable_options`` searches them, keeping
        only the expiration date, strike and type asked; each ticker is trimmed, upper-cased
        and asked once. The indexes SPX, NDX, VIX, RUT and XSP are accepted too, with the options
        of every chain an index lists. Nothing is remembered: every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int`` greater than zero.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Each ticker's options in search order, ticker by ticker; an ``UnknownSymbol``
            in the place of a ticker Robinhood doesn't know, and a ``NoTradableChain`` in
            the place of one with no tradable option chain, for which no market data is
            read; ``[]`` when none. An option Robinhood has no market data for yet comes
            with ``quote`` ``None``.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included.
            ValueError: A blank ticker or one holding a comma, a malformed date, a strike that
                isn't a finite number, a ``strike_price`` at or below zero or a type other than
                call or put.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed.
        """
        return await self._run(
            options_by_expiration_and_strike(
                self._state, input_symbols, expiration_date, strike_price, option_type
            )
        )

    @requires_login
    async def find_options_by_specific_profitability(
        self, input_symbols: Symbols, **options: Unpack[ProfitabilityKeywords]
    ) -> list[QuotedOption | UnknownSymbol | NoTradableChain]:
        """Find each ticker's tradable options whose chance of profit lies in a range.

        Each ticker's options are searched as ``find_tradable_options`` searches them, keeping
        only those that equal the filters given and whose chance of profit lies between the
        floor and the ceiling, both included. An option with no market data yet, or no chance
        of profit, is left out. Each ticker is trimmed, upper-cased and asked once. The
        indexes SPX, NDX, VIX, RUT and XSP are accepted too, with the options of every chain an
        index lists. Nothing is remembered: every call asks Robinhood.

        Args:
            input_symbols: One ticker, or an iterable of tickers.
            **options: Only these keywords, each optional; any other raises
                ``TypeError``, and a filter given as ``None`` is the same as one left out:

                - ``expiration_date``: only options expiring on this day, a
                  ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.
                - ``strike_price``: only options of this strike, a ``Decimal``, ``str`` or
                  ``int`` greater than zero.
                - ``option_type``: only ``"call"`` or only ``"put"`` options, in any case.
                - ``type_profit``: the chance compared, ``"chance_of_profit_short"``
                  (the default) or ``"chance_of_profit_long"``.
                - ``profit_floor``: the lowest chance kept, a fraction from 0 to 1 given
                  as a ``Decimal``, ``str`` or ``int``; ``0`` by default.
                - ``profit_ceiling``: the highest chance kept, a fraction from 0 to 1
                  given as a ``Decimal``, ``str`` or ``int``; ``1`` by default.

        Returns:
            Each ticker's options kept, in search order, ticker by ticker; an
            ``UnknownSymbol`` in the place of a ticker Robinhood doesn't know, and a
            ``NoTradableChain`` in the place of one with no tradable option chain, for
            which no market data is read; ``[]`` when none.

        Raises:
            LoginRequiredError: The client isn't logged in.
            TypeError: A keyword the finder doesn't take, or an argument of the wrong type, a
                ``datetime`` expiration date or a ``float`` or ``bool`` strike or bound
                included.
            ValueError: A blank ticker or one holding a comma, a malformed date, a strike or
                bound that isn't a finite number, a ``strike_price`` at or below zero, a bound
                that isn't from 0 to 1, a floor above the ceiling, a type other than call or
                put, or another ``type_profit``.
            OptionNotFoundError: A market-data answer has no entry for an option found.
            UnexpectedResponseError: An answer isn't the shape the call reads, such as a
                market-data answer without a ``results`` list.
            IncompleteResponseError: An option found has no ``id``, or an index's chain
                has no ``symbol``.
            UnreadableFieldError: A record can't be read.
            RequestFailedError: A request failed.
        """
        return await self._run(options_by_profitability(self._state, input_symbols, options))
