"""The option lookup methods of ``Client`` and ``AsyncClient``, each a pair over one routine."""

import datetime
from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore
from greenrobin_stocks._options._lookups.by_id import option_for_id
from greenrobin_stocks._options._lookups.chains import chain_for_symbol
from greenrobin_stocks._options._lookups.checks import OptionType
from greenrobin_stocks._options._lookups.models import OptionChain, OptionInstrument
from greenrobin_stocks._options._lookups.search import (
    option_for_contract,
    tradable_options,
)


class SyncMethods(SyncCore):
    """The option chain and option lookups on ``Client``."""

    def get_chains(self, symbol: str) -> OptionChain:
        """Read a ticker's option chain.

        SPX, NDX, VIX, RUT and XSP are accepted too. For an index listing several chains, the
        chain returned is the one whose symbol is the index's own (SPX's ``SPX`` chain beside
        ``SPXW``); when none or several are, ``AmbiguousOptionError`` names every listed
        chain.

        The symbol is trimmed and upper-cased. Nothing is remembered: every call asks
        Robinhood.

        Args:
            symbol: The ticker.

        Returns:
            The chain.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain.
            AmbiguousOptionError: An index lists several chains and not exactly one carries
                its own symbol.
            UnexpectedResponseError: An answer isn't the record or page asked for.
            IncompleteResponseError: The chain has no ``id``, or an index's chain has no
                ``symbol``.
            UnreadableFieldError: The chain answer isn't an object, or a field the call reads
                can't be read.
            RequestFailedError: A request failed.
        """
        return self._run(chain_for_symbol(self._state, symbol))

    def find_tradable_options(
        self,
        symbol: str,
        *,
        expiration_date: str | datetime.date | None = None,
        strike_price: Decimal | str | int | None = None,
        option_type: OptionType | None = None,
    ) -> list[OptionInstrument]:
        """List a ticker's active options, from every page, narrowed by the filters given.

        The symbol is trimmed and upper-cased. A filter left ``None`` is not sent. A filter
        given is also checked on each option Robinhood answers: an option of another
        expiration date, strike or type, or lacking that field, is dropped. So is an option
        that isn't ``active``, or that belongs to another chain than the one searched.
        Strikes compare as numbers, so ``"122.50"`` matches ``122.5``. Nothing is
        remembered: every call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too: an index's options come from every
        chain its record lists, in listed order, each with its ``chain_id`` and
        ``chain_symbol``. Where two of those chains list the same contract, the one-option
        lookup raises ``AmbiguousOptionError``; this list returns both.

        Args:
            symbol: The ticker.
            expiration_date: Only options expiring on this day, a ``datetime.date`` or a
                ``str`` written ``YYYY-MM-DD``.
            strike_price: Only options of this strike, a ``Decimal``, ``str`` or ``int`` greater
                than zero.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Every option Robinhood answers that fits the filters, is ``active`` and belongs
            to the chain searched, in page order; ``[]`` when none.

        Raises:
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included.
            ValueError: A blank symbol or one holding a comma, a malformed date, a strike that
                isn't a finite number, a ``strike_price`` at or below zero, or a type other
                than call or put.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain.
            UnexpectedResponseError: An answer isn't the shape the call reads.
            IncompleteResponseError: An index's chain has no ``symbol``.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, or a search result.
            RequestFailedError: A request failed.
        """
        return self._run(
            tradable_options(
                self._state,
                symbol,
                expiration_date=expiration_date,
                strike_price=strike_price,
                option_type=option_type,
            )
        )

    def get_option_instrument_data(
        self,
        symbol: str,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        option_type: OptionType,
    ) -> OptionInstrument:
        """Read the one active option of a ticker, expiration date, strike and type.

        A result is returned only if its expiration date, strike, type and chain all equal
        what was asked. The symbol is trimmed and upper-cased. Nothing is remembered: every
        call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too, searched on every chain the index's
        record lists; a contract two of those chains list raises ``AmbiguousOptionError``
        naming both candidates.

        Args:
            symbol: The ticker.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int`` greater than zero.
            option_type: ``"call"`` or ``"put"``, in any case.

        Returns:
            The option, with its ``id`` and ``url``.

        Raises:
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included.
            ValueError: A blank symbol or one holding a comma, a malformed date, a strike that
                isn't a finite number, a ``strike_price`` at or below zero, or a type other
                than call or put.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain.
            OptionNotFoundError: No option matches.
            AmbiguousOptionError: Several options match, in one chain or in two.
            UnexpectedResponseError: An answer isn't the shape the lookup reads.
            IncompleteResponseError: The match has no ``id`` or no ``url``, or an index's
                chain has no ``symbol``.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, or a search result.
            RequestFailedError: A request failed.
        """
        return self._run(
            option_for_contract(
                self._state,
                symbol,
                expiration_date,
                strike_price,
                option_type,
                method="get_option_instrument_data",
            )
        ).option

    def get_option_instrument_data_by_id(self, option_id: str) -> OptionInstrument:
        """Read one option by its id, with one request.

        Nothing is remembered: every call asks Robinhood.

        Args:
            option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The option, with its ``id`` and ``url``, whatever its ``state``.

        Raises:
            TypeError: ``option_id`` isn't a ``str``.
            ValueError: ``option_id`` isn't an id.
            OptionNotFoundError: Robinhood has no option of that id.
            UnexpectedResponseError: The answer is the record of another option.
            IncompleteResponseError: The record has no ``id`` or no ``url``.
            UnreadableFieldError: The answer isn't an object, or a field can't be read.
            RequestFailedError: A request failed.
        """
        return self._run(option_for_id(self._state, option_id)).option


class AsyncMethods(AsyncCore):
    """The option chain and option lookups on ``AsyncClient``, as coroutines."""

    async def get_chains(self, symbol: str) -> OptionChain:
        """Read a ticker's option chain.

        SPX, NDX, VIX, RUT and XSP are accepted too. For an index listing several chains, the
        chain returned is the one whose symbol is the index's own (SPX's ``SPX`` chain beside
        ``SPXW``); when none or several are, ``AmbiguousOptionError`` names every listed
        chain.

        The symbol is trimmed and upper-cased. Nothing is remembered: every call asks
        Robinhood.

        Args:
            symbol: The ticker.

        Returns:
            The chain.

        Raises:
            TypeError: ``symbol`` isn't a ``str``.
            ValueError: ``symbol`` is empty after trimming or holds a comma.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain.
            AmbiguousOptionError: An index lists several chains and not exactly one carries
                its own symbol.
            UnexpectedResponseError: An answer isn't the record or page asked for.
            IncompleteResponseError: The chain has no ``id``, or an index's chain has no
                ``symbol``.
            UnreadableFieldError: The chain answer isn't an object, or a field the call reads
                can't be read.
            RequestFailedError: A request failed.
        """
        return await self._run(chain_for_symbol(self._state, symbol))

    async def find_tradable_options(
        self,
        symbol: str,
        *,
        expiration_date: str | datetime.date | None = None,
        strike_price: Decimal | str | int | None = None,
        option_type: OptionType | None = None,
    ) -> list[OptionInstrument]:
        """List a ticker's active options, from every page, narrowed by the filters given.

        The symbol is trimmed and upper-cased. A filter left ``None`` is not sent. A filter
        given is also checked on each option Robinhood answers: an option of another
        expiration date, strike or type, or lacking that field, is dropped. So is an option
        that isn't ``active``, or that belongs to another chain than the one searched.
        Strikes compare as numbers, so ``"122.50"`` matches ``122.5``. Nothing is
        remembered: every call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too: an index's options come from every
        chain its record lists, in listed order, each with its ``chain_id`` and
        ``chain_symbol``. Where two of those chains list the same contract, the one-option
        lookup raises ``AmbiguousOptionError``; this list returns both.

        Args:
            symbol: The ticker.
            expiration_date: Only options expiring on this day, a ``datetime.date`` or a
                ``str`` written ``YYYY-MM-DD``.
            strike_price: Only options of this strike, a ``Decimal``, ``str`` or ``int`` greater
                than zero.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Every option Robinhood answers that fits the filters, is ``active`` and belongs
            to the chain searched, in page order; ``[]`` when none.

        Raises:
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included.
            ValueError: A blank symbol or one holding a comma, a malformed date, a strike that
                isn't a finite number, a ``strike_price`` at or below zero, or a type other
                than call or put.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain.
            UnexpectedResponseError: An answer isn't the shape the call reads.
            IncompleteResponseError: An index's chain has no ``symbol``.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, or a search result.
            RequestFailedError: A request failed.
        """
        return await self._run(
            tradable_options(
                self._state,
                symbol,
                expiration_date=expiration_date,
                strike_price=strike_price,
                option_type=option_type,
            )
        )

    async def get_option_instrument_data(
        self,
        symbol: str,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        option_type: OptionType,
    ) -> OptionInstrument:
        """Read the one active option of a ticker, expiration date, strike and type.

        A result is returned only if its expiration date, strike, type and chain all equal
        what was asked. The symbol is trimmed and upper-cased. Nothing is remembered: every
        call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too, searched on every chain the index's
        record lists; a contract two of those chains list raises ``AmbiguousOptionError``
        naming both candidates.

        Args:
            symbol: The ticker.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int`` greater than zero.
            option_type: ``"call"`` or ``"put"``, in any case.

        Returns:
            The option, with its ``id`` and ``url``.

        Raises:
            TypeError: An argument of the wrong type, a ``datetime`` expiration date or a
                ``float`` or ``bool`` strike included.
            ValueError: A blank symbol or one holding a comma, a malformed date, a strike that
                isn't a finite number, a ``strike_price`` at or below zero, or a type other
                than call or put.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain.
            OptionNotFoundError: No option matches.
            AmbiguousOptionError: Several options match, in one chain or in two.
            UnexpectedResponseError: An answer isn't the shape the lookup reads.
            IncompleteResponseError: The match has no ``id`` or no ``url``, or an index's
                chain has no ``symbol``.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, or a search result.
            RequestFailedError: A request failed.
        """
        found = await self._run(
            option_for_contract(
                self._state,
                symbol,
                expiration_date,
                strike_price,
                option_type,
                method="get_option_instrument_data",
            )
        )
        return found.option

    async def get_option_instrument_data_by_id(self, option_id: str) -> OptionInstrument:
        """Read one option by its id, with one request.

        Nothing is remembered: every call asks Robinhood.

        Args:
            option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The option, with its ``id`` and ``url``, whatever its ``state``.

        Raises:
            TypeError: ``option_id`` isn't a ``str``.
            ValueError: ``option_id`` isn't an id.
            OptionNotFoundError: Robinhood has no option of that id.
            UnexpectedResponseError: The answer is the record of another option.
            IncompleteResponseError: The record has no ``id`` or no ``url``.
            UnreadableFieldError: The answer isn't an object, or a field can't be read.
            RequestFailedError: A request failed.
        """
        return (await self._run(option_for_id(self._state, option_id))).option
