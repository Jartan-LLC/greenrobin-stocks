"""The crypto methods of ``Client`` and ``AsyncClient``: each guarded, over one routine.

The two mixins hold the same methods with the same docstrings, and nothing else, so the
clients' member check finds no helper to clash with when the order methods join them.
"""

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._crypto.models import (
    CryptoAccount,
    CryptoHistoricalBar,
    CryptoPosition,
    CryptoQuote,
    CurrencyPair,
)
from greenrobin_stocks._crypto.reads import (
    read_account,
    read_historicals,
    read_open_positions,
    read_pair_by_id,
    read_pair_by_symbol,
    read_pair_id,
    read_pairs,
    read_positions,
    read_quote,
    read_quote_by_id,
)


class SyncMethods(SyncCore):
    """The crypto methods on ``Client``."""

    @requires_login
    def load_crypto_profile(self) -> CryptoAccount | None:
        """Read the login's crypto account.

        Returns:
            The crypto account, or ``None`` when the login has no crypto account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_account(self._state))

    @requires_login
    def get_crypto_currency_pairs(self) -> list[CurrencyPair]:
        """Read every crypto currency pair, with its exact order increments.

        Returns:
            Every pair, in Robinhood's order, from every page; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_pairs(self._state))

    @requires_login
    def get_crypto_info(self, symbol: str) -> CurrencyPair:
        """Read the currency pair of one crypto asset, matched by its asset code.

        Every call reads the pairs again; nothing is remembered.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The first pair, in Robinhood's order, whose asset currency's code is the symbol.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
        """
        return self._run(read_pair_by_symbol(self._state, symbol))

    @requires_login
    def get_crypto_info_by_id(self, crypto_id: str) -> CurrencyPair:
        """Read the currency pair with one pair id.

        It reads the pairs list and picks the pair with that id; every call reads it again.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair with that id.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownCryptoPairError: No pair has the id.
        """
        return self._run(read_pair_by_id(self._state, crypto_id))

    @requires_login
    def get_crypto_id(self, symbol: str) -> str:
        """Read the pair id of one crypto asset, matched by its asset code.

        Every call reads the pairs again; nothing is remembered.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The id of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
            UnexpectedResponseError: The pair found has no id.
        """
        return self._run(read_pair_id(self._state, symbol))

    @requires_login
    def get_crypto_quote(self, symbol: str) -> CryptoQuote:
        """Read the quote of one crypto asset, matched by its asset code.

        It reads the pairs to find the pair's id, then its quote; an unknown symbol sends no
        quote request.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The quote of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
            UnexpectedResponseError: The pair found has no id.
        """
        return self._run(read_quote(self._state, symbol))

    @requires_login
    def get_crypto_quote_from_id(self, crypto_id: str) -> CryptoQuote:
        """Read the quote of the currency pair with one pair id.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair's quote.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_quote_by_id(self._state, crypto_id))

    @requires_login
    def get_crypto_historicals(
        self, symbol: str, *, interval: str = "hour", span: str = "week", bounds: str = "24_7"
    ) -> list[CryptoHistoricalBar]:
        """Read the historical bars of one crypto asset, matched by its asset code.

        The arguments are checked before any request, the pairs read included. It reads the
        pairs to find the pair's id, then its historicals; an unknown symbol sends no
        historicals request.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.
            interval: Each bar's length: ``minute``, ``15second``, ``5minute``,
                ``10minute``, ``hour``, ``day`` or ``week``.
            span: How far back the bars go: ``hour``, ``day``, ``week``, ``month``,
                ``3month``, ``year`` or ``5year``.
            bounds: Which hours the bars cover: ``24_7``, ``extended``, ``regular`` or
                ``trading``. ``extended`` and ``trading`` need ``span="day"``.

        Returns:
            One bar per data point, in Robinhood's order, each carrying the answer's
            symbol; ``[]`` when the answer holds no data point.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
            ValueError: Also for an ``interval``, ``span`` or ``bounds`` outside its list,
                or ``extended`` or ``trading`` bounds with another span; nothing is sent.
            UnexpectedResponseError: The pair found has no id, or the answer has no
                ``data_points`` list.
        """
        return self._run(
            read_historicals(self._state, symbol, interval=interval, span=span, bounds=bounds)
        )

    @requires_login
    def get_crypto_positions(self) -> list[CryptoPosition]:
        """Read every crypto position, zero quantities included.

        Returns:
            Every position, in Robinhood's order, from every page; ``[]`` when there are
            none, as with no crypto account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_positions(self._state))

    @requires_login
    def get_open_crypto_positions(self) -> list[CryptoPosition]:
        """Read the crypto positions still held: those with a non-zero quantity.

        It asks Robinhood with ``nonzero=true``, and also drops any position whose quantity
        is zero or absent, in case Robinhood ignores the parameter.

        Returns:
            The positions held, in Robinhood's order, from every page; ``[]`` when there
            are none, as with no crypto account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return self._run(read_open_positions(self._state))


class AsyncMethods(AsyncCore):
    """The crypto methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def load_crypto_profile(self) -> CryptoAccount | None:
        """Read the login's crypto account.

        Returns:
            The crypto account, or ``None`` when the login has no crypto account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_account(self._state))

    @requires_login
    async def get_crypto_currency_pairs(self) -> list[CurrencyPair]:
        """Read every crypto currency pair, with its exact order increments.

        Returns:
            Every pair, in Robinhood's order, from every page; ``[]`` when there are none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_pairs(self._state))

    @requires_login
    async def get_crypto_info(self, symbol: str) -> CurrencyPair:
        """Read the currency pair of one crypto asset, matched by its asset code.

        Every call reads the pairs again; nothing is remembered.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The first pair, in Robinhood's order, whose asset currency's code is the symbol.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
        """
        return await self._run(read_pair_by_symbol(self._state, symbol))

    @requires_login
    async def get_crypto_info_by_id(self, crypto_id: str) -> CurrencyPair:
        """Read the currency pair with one pair id.

        It reads the pairs list and picks the pair with that id; every call reads it again.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair with that id.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownCryptoPairError: No pair has the id.
        """
        return await self._run(read_pair_by_id(self._state, crypto_id))

    @requires_login
    async def get_crypto_id(self, symbol: str) -> str:
        """Read the pair id of one crypto asset, matched by its asset code.

        Every call reads the pairs again; nothing is remembered.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The id of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
            UnexpectedResponseError: The pair found has no id.
        """
        return await self._run(read_pair_id(self._state, symbol))

    @requires_login
    async def get_crypto_quote(self, symbol: str) -> CryptoQuote:
        """Read the quote of one crypto asset, matched by its asset code.

        It reads the pairs to find the pair's id, then its quote; an unknown symbol sends no
        quote request.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.

        Returns:
            The quote of the pair ``get_crypto_info`` finds.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
            UnexpectedResponseError: The pair found has no id.
        """
        return await self._run(read_quote(self._state, symbol))

    @requires_login
    async def get_crypto_quote_from_id(self, crypto_id: str) -> CryptoQuote:
        """Read the quote of the currency pair with one pair id.

        Args:
            crypto_id: The pair's id, as ``get_crypto_id`` returns it.

        Returns:
            The pair's quote.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_quote_by_id(self._state, crypto_id))

    @requires_login
    async def get_crypto_historicals(
        self, symbol: str, *, interval: str = "hour", span: str = "week", bounds: str = "24_7"
    ) -> list[CryptoHistoricalBar]:
        """Read the historical bars of one crypto asset, matched by its asset code.

        The arguments are checked before any request, the pairs read included. It reads the
        pairs to find the pair's id, then its historicals; an unknown symbol sends no
        historicals request.

        Args:
            symbol: The asset's code, such as ``"DOGE"``, in any case, surrounding spaces
                ignored.
            interval: Each bar's length: ``minute``, ``15second``, ``5minute``,
                ``10minute``, ``hour``, ``day`` or ``week``.
            span: How far back the bars go: ``hour``, ``day``, ``week``, ``month``,
                ``3month``, ``year`` or ``5year``.
            bounds: Which hours the bars cover: ``24_7``, ``extended``, ``regular`` or
                ``trading``. ``extended`` and ``trading`` need ``span="day"``.

        Returns:
            One bar per data point, in Robinhood's order, each carrying the answer's
            symbol; ``[]`` when the answer holds no data point.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
            UnknownCryptoPairError: No pair has the symbol as its asset code.
            TypeError: ``symbol`` isn't a ``str``; nothing is sent.
            ValueError: ``symbol`` is empty once trimmed; nothing is sent.
            ValueError: Also for an ``interval``, ``span`` or ``bounds`` outside its list,
                or ``extended`` or ``trading`` bounds with another span; nothing is sent.
            UnexpectedResponseError: The pair found has no id, or the answer has no
                ``data_points`` list.
        """
        return await self._run(
            read_historicals(self._state, symbol, interval=interval, span=span, bounds=bounds)
        )

    @requires_login
    async def get_crypto_positions(self) -> list[CryptoPosition]:
        """Read every crypto position, zero quantities included.

        Returns:
            Every position, in Robinhood's order, from every page; ``[]`` when there are
            none, as with no crypto account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_positions(self._state))

    @requires_login
    async def get_open_crypto_positions(self) -> list[CryptoPosition]:
        """Read the crypto positions still held: those with a non-zero quantity.

        It asks Robinhood with ``nonzero=true``, and also drops any position whose quantity
        is zero or absent, in case Robinhood ignores the parameter.

        Returns:
            The positions held, in Robinhood's order, from every page; ``[]`` when there
            are none, as with no crypto account.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            RequestFailedError: A request failed: its kind, such as
                ``RequestRefusedError`` for an error status, ``RequestTimeoutError``,
                ``ConnectionFailedError`` or ``UnexpectedResponseError`` for a body that
                can't be read, says how.
            UnreadableFieldError: Robinhood answered with a value a field can't read.
        """
        return await self._run(read_open_positions(self._state))
