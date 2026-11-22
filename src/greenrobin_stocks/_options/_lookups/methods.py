"""The option lookup methods of ``Client`` and ``AsyncClient``, each a thin pair over one routine.

The private helpers ``_id_for_chain``, ``_id_for_option`` and ``_id_for_group`` build on the
routines ``get_chains`` and ``get_option_instrument_data`` run, so a helper and a public method
can't disagree.
"""

from decimal import Decimal

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._options._lookups.by_id import option_for_id
from greenrobin_stocks._options._lookups.chains import (
    chain_for_symbol,
    chain_id_for_symbol,
    group_id_for_symbol,
)
from greenrobin_stocks._options._lookups.models import OptionChain, OptionInstrument
from greenrobin_stocks._options._lookups.search import (
    option_for_contract,
    option_id_for_contract,
    tradable_options,
)


class SyncMethods(SyncCore):
    """The option chain and option lookups on ``Client``."""

    def get_chains(self, symbol: str) -> OptionChain:
        """Read a ticker's option chain; for a stock, two requests: the instrument, then the chain.

        SPX, NDX, VIX, RUT and XSP are accepted too, read through Robinhood's index record
        and one request per chain it lists. For an index listing several chains, the chain
        returned is the one whose symbol is the index's own (SPX's ``SPX`` chain beside
        ``SPXW``); when none or several are, ``AmbiguousOptionError`` names every listed
        chain. Only the returned chain is read into a model, so another listed chain with a
        value a field can't read doesn't stop the call.

        The symbol is trimmed and upper-cased. Nothing is remembered: every call asks
        Robinhood.

        Args:
            symbol: The ticker.

        Returns:
            The chain.

        Raises:
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty after trimming; nothing is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain; no chain request is sent.
            AmbiguousOptionError: An index lists several chains and not exactly one carries
                its own symbol.
            UnexpectedResponseError: The chain answer, or an index's record or chain page,
                isn't the one asked for.
            IncompleteResponseError: The chain has no ``id``, or an index's chain has no
                ``symbol``.
            UnreadableFieldError: The chain answer isn't an object; or the symbol's
                instrument, an index's record, the returned chain, or the ``symbol`` of a
                chain an index lists can't be read.
            RequestFailedError: A request failed.
        """
        return self._run(chain_for_symbol(self._state, symbol))

    @requires_login
    def find_tradable_options(
        self,
        symbol: str,
        *,
        expiration_date: str | None = None,
        strike_price: Decimal | str | int | None = None,
        option_type: str | None = None,
    ) -> list[OptionInstrument]:
        """List a ticker's active options, from every page, narrowed by the filters given.

        The symbol is trimmed and upper-cased. A filter left ``None`` is not sent. A filter
        given is also checked on each option Robinhood answers: an option of another
        expiration date, strike or type, or lacking that field, is dropped. Strikes
        compare as numbers, so ``"122.50"`` matches ``122.5``. Nothing is remembered:
        every call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too: an index's options come from every
        chain its record lists, in listed order, each with its ``chain_id`` and
        ``chain_symbol``. Where two of those chains list the same contract, the one-option
        lookup raises ``AmbiguousOptionError``; this list returns both.

        Args:
            symbol: The ticker.
            expiration_date: Only options expiring on this ``YYYY-MM-DD`` date.
            strike_price: Only options of this strike, a ``Decimal``, ``str`` or ``int``.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Every option Robinhood answers that fits the filters, in page order; ``[]``
            when none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument of the wrong type, a ``float`` or ``bool`` strike
                included; nothing is sent.
            ValueError: A blank symbol, a malformed date, a strike that isn't a finite
                number, or a type other than call or put; nothing is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain; no option request is
                sent.
            UnexpectedResponseError: An answer isn't the shape the call reads.
            IncompleteResponseError: An index's chain has no ``symbol``.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, or a search result.
            RequestFailedError: A request failed; no partial list is returned.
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
        expiration_date: str,
        strike_price: Decimal | str | int,
        option_type: str,
    ) -> OptionInstrument:
        """Read the one active option of a ticker, expiration date, strike and type.

        For a stock, one instrument request, then the option search, every page of it,
        and nothing else. A result is returned only if its expiration date, strike, type
        and chain all equal what was asked. The symbol is trimmed and upper-cased.
        Nothing is remembered: every call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too, searched on every chain the index's
        record lists; a contract two of those chains list raises ``AmbiguousOptionError``
        naming both candidates.

        Args:
            symbol: The ticker.
            expiration_date: The ``YYYY-MM-DD`` expiration date.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
            option_type: ``"call"`` or ``"put"``, in any case.

        Returns:
            The option, with its ``id`` and ``url``.

        Raises:
            TypeError: An argument of the wrong type, a ``float`` or ``bool`` strike
                included; nothing is sent.
            ValueError: A blank symbol, a malformed date, a strike that isn't a finite
                number, or a type other than call or put; nothing is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain; no option request is
                sent.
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
            option_for_contract(self._state, symbol, expiration_date, strike_price, option_type)
        )

    def get_option_instrument_data_by_id(self, option_id: str) -> OptionInstrument:
        """Read one option by its id, with one request.

        Nothing is remembered: every call asks Robinhood.

        Args:
            option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The option, with its ``id`` and ``url``.

        Raises:
            TypeError: ``option_id`` isn't a ``str``; nothing is sent.
            ValueError: ``option_id`` isn't an id; nothing is sent.
            OptionNotFoundError: Robinhood has no option of that id.
            UnexpectedResponseError: The answer is the record of another option.
            IncompleteResponseError: The record has no ``id`` or no ``url``.
            UnreadableFieldError: The answer isn't an object, or a field can't be read.
            RequestFailedError: Any other request failure.
        """
        return self._run(option_for_id(self._state, option_id))

    def _id_for_chain(self, symbol: str) -> str:
        """The id of a ticker's tradable option chain, as ``get_chains`` picks the chain."""
        return self._run(chain_id_for_symbol(self._state, symbol))

    def _id_for_option(
        self,
        symbol: str,
        expiration_date: str,
        strike_price: Decimal | str | int,
        option_type: str,
    ) -> str:
        """The id of the one option ``get_option_instrument_data`` returns."""
        return self._run(
            option_id_for_contract(self._state, symbol, expiration_date, strike_price, option_type)
        )

    def _id_for_group(self, symbol: str) -> str:
        """The id of the first underlying instrument of the chain ``get_chains`` returns."""
        return self._run(group_id_for_symbol(self._state, symbol))


class AsyncMethods(AsyncCore):
    """The option chain and option lookups on ``AsyncClient``, as coroutines."""

    async def get_chains(self, symbol: str) -> OptionChain:
        """Read a ticker's option chain, as ``Client.get_chains`` does.

        SPX, NDX, VIX, RUT and XSP are accepted too, read through Robinhood's index record
        and one request per chain it lists. For an index listing several chains, the chain
        returned is the one whose symbol is the index's own (SPX's ``SPX`` chain beside
        ``SPXW``); when none or several are, ``AmbiguousOptionError`` names every listed
        chain. Only the returned chain is read into a model, so another listed chain with a
        value a field can't read doesn't stop the call.

        Args:
            symbol: The ticker.

        Returns:
            The chain.

        Raises:
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty after trimming; nothing is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain; no chain request is sent.
            AmbiguousOptionError: An index lists several chains and not exactly one carries
                its own symbol.
            UnexpectedResponseError: The chain answer, or an index's record or chain page,
                isn't the one asked for.
            IncompleteResponseError: The chain has no ``id``, or an index's chain has no
                ``symbol``.
            UnreadableFieldError: The chain answer isn't an object; or the symbol's
                instrument, an index's record, the returned chain, or the ``symbol`` of a
                chain an index lists can't be read.
            RequestFailedError: A request failed.
        """
        return await self._run(chain_for_symbol(self._state, symbol))

    @requires_login
    async def find_tradable_options(
        self,
        symbol: str,
        *,
        expiration_date: str | None = None,
        strike_price: Decimal | str | int | None = None,
        option_type: str | None = None,
    ) -> list[OptionInstrument]:
        """List a ticker's active options, as ``Client.find_tradable_options`` does.

        SPX, NDX, VIX, RUT and XSP are accepted too: an index's options come from every
        chain its record lists, in listed order, each with its ``chain_id`` and
        ``chain_symbol``. Where two of those chains list the same contract, the one-option
        lookup raises ``AmbiguousOptionError``; this list returns both.

        Args:
            symbol: The ticker.
            expiration_date: Only options expiring on this ``YYYY-MM-DD`` date.
            strike_price: Only options of this strike, a ``Decimal``, ``str`` or ``int``.
            option_type: Only ``"call"`` or only ``"put"`` options, in any case.

        Returns:
            Every option Robinhood answers that fits the filters, in page order; ``[]``
            when none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: An argument of the wrong type, a ``float`` or ``bool`` strike
                included; nothing is sent.
            ValueError: A blank symbol, a malformed date, a strike that isn't a finite
                number, or a type other than call or put; nothing is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain; no option request is
                sent.
            UnexpectedResponseError: An answer isn't the shape the call reads.
            IncompleteResponseError: An index's chain has no ``symbol``.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, or a search result.
            RequestFailedError: A request failed; no partial list is returned.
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
        expiration_date: str,
        strike_price: Decimal | str | int,
        option_type: str,
    ) -> OptionInstrument:
        """Read the one active option of a contract, as ``Client.get_option_instrument_data`` does.

        SPX, NDX, VIX, RUT and XSP are accepted too, searched on every chain the index's
        record lists; a contract two of those chains list raises ``AmbiguousOptionError``
        naming both candidates.

        Args:
            symbol: The ticker.
            expiration_date: The ``YYYY-MM-DD`` expiration date.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
            option_type: ``"call"`` or ``"put"``, in any case.

        Returns:
            The option, with its ``id`` and ``url``.

        Raises:
            TypeError: An argument of the wrong type, a ``float`` or ``bool`` strike
                included; nothing is sent.
            ValueError: A blank symbol, a malformed date, a strike that isn't a finite
                number, or a type other than call or put; nothing is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain; no option request is
                sent.
            OptionNotFoundError: No option matches.
            AmbiguousOptionError: Several options match, in one chain or in two.
            UnexpectedResponseError: An answer isn't the shape the lookup reads.
            IncompleteResponseError: The match has no ``id`` or no ``url``, or an index's
                chain has no ``symbol``.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, or a search result.
            RequestFailedError: A request failed.
        """
        return await self._run(
            option_for_contract(self._state, symbol, expiration_date, strike_price, option_type)
        )

    async def get_option_instrument_data_by_id(self, option_id: str) -> OptionInstrument:
        """Read one option by its id, as ``Client.get_option_instrument_data_by_id`` does.

        Args:
            option_id: The option id, 8-4-4-4-12 hexadecimal digits in either case.

        Returns:
            The option, with its ``id`` and ``url``.

        Raises:
            TypeError: ``option_id`` isn't a ``str``; nothing is sent.
            ValueError: ``option_id`` isn't an id; nothing is sent.
            OptionNotFoundError: Robinhood has no option of that id.
            UnexpectedResponseError: The answer is the record of another option.
            IncompleteResponseError: The record has no ``id`` or no ``url``.
            UnreadableFieldError: The answer isn't an object, or a field can't be read.
            RequestFailedError: Any other request failure.
        """
        return await self._run(option_for_id(self._state, option_id))

    async def _id_for_chain(self, symbol: str) -> str:
        """The id of a ticker's tradable option chain, as ``get_chains`` picks the chain."""
        return await self._run(chain_id_for_symbol(self._state, symbol))

    async def _id_for_option(
        self,
        symbol: str,
        expiration_date: str,
        strike_price: Decimal | str | int,
        option_type: str,
    ) -> str:
        """The id of the one option ``get_option_instrument_data`` returns."""
        return await self._run(
            option_id_for_contract(self._state, symbol, expiration_date, strike_price, option_type)
        )

    async def _id_for_group(self, symbol: str) -> str:
        """The id of the first underlying instrument of the chain ``get_chains`` returns."""
        return await self._run(group_id_for_symbol(self._state, symbol))
