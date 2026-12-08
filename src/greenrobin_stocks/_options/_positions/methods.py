"""The option position and price-history methods of ``Client`` and ``AsyncClient``.

Each is a thin pair over one routine, so the two clients can't differ. The position reads
need a logged-in client; the price history doesn't.
"""

import datetime
from decimal import Decimal
from typing import Unpack

from greenrobin_stocks._core import AsyncCore, SyncCore, requires_login
from greenrobin_stocks._options._positions.history import (
    OptionHistoricalsKeywords,
    option_history,
)
from greenrobin_stocks._options._positions.models import (
    OptionAggregatePosition,
    OptionHistoricalBar,
    OptionPosition,
)
from greenrobin_stocks._options._positions.positions import position_list
from greenrobin_stocks._options._positions.urls import AGGREGATE_POSITIONS, OPTION_POSITIONS


class SyncMethods(SyncCore):
    """The option position and price-history methods on ``Client``."""

    @requires_login
    def get_all_option_positions(
        self, *, account_number: str | None = None
    ) -> list[OptionPosition]:
        """Read every option position, zero quantities included, from every page.

        With no ``account_number`` the read covers every account; with one, that account
        only. Nothing is remembered: every call asks Robinhood.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            The positions, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` is neither ``None`` nor a ``str``; nothing is
                sent.
            ValueError: ``account_number`` is empty, or holds anything but ASCII letters
                and digits; nothing is sent.
            UnreadableFieldError: A position can't be read.
            RequestFailedError: A page failed; no partial list is returned.
        """
        return self._run(
            position_list(
                self._state,
                OPTION_POSITIONS,
                OptionPosition,
                account_number=account_number,
                open_only=False,
            )
        )

    @requires_login
    def get_open_option_positions(
        self, *, account_number: str | None = None
    ) -> list[OptionPosition]:
        """Read the option positions with a non-zero quantity, from every page.

        Robinhood is asked for non-zero positions only, and every position it answers is
        returned. With no ``account_number`` the read covers every account; with one, that
        account only. Nothing is remembered: every call asks Robinhood.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            The open positions, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` is neither ``None`` nor a ``str``; nothing is
                sent.
            ValueError: ``account_number`` is empty, or holds anything but ASCII letters
                and digits; nothing is sent.
            UnreadableFieldError: A position can't be read.
            RequestFailedError: A page failed; no partial list is returned.
        """
        return self._run(
            position_list(
                self._state,
                OPTION_POSITIONS,
                OptionPosition,
                account_number=account_number,
                open_only=True,
            )
        )

    @requires_login
    def get_aggregate_positions(
        self, *, account_number: str | None = None
    ) -> list[OptionAggregatePosition]:
        """Read every option strategy, its legs grouped, zero quantities included.

        With no ``account_number`` the read covers every account; with one, that account
        only. Nothing is remembered: every call asks Robinhood.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            The strategies, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` is neither ``None`` nor a ``str``; nothing is
                sent.
            ValueError: ``account_number`` is empty, or holds anything but ASCII letters
                and digits; nothing is sent.
            UnreadableFieldError: A strategy or a leg can't be read.
            RequestFailedError: A page failed; no partial list is returned.
        """
        return self._run(
            position_list(
                self._state,
                AGGREGATE_POSITIONS,
                OptionAggregatePosition,
                account_number=account_number,
                open_only=False,
            )
        )

    @requires_login
    def get_aggregate_open_positions(
        self, *, account_number: str | None = None
    ) -> list[OptionAggregatePosition]:
        """Read the option strategies with a non-zero quantity, their legs grouped.

        Robinhood is asked for non-zero strategies only, and every strategy it answers is
        returned. With no ``account_number`` the read covers every account; with one, that
        account only. Nothing is remembered: every call asks Robinhood.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            The open strategies, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` is neither ``None`` nor a ``str``; nothing is
                sent.
            ValueError: ``account_number`` is empty, or holds anything but ASCII letters
                and digits; nothing is sent.
            UnreadableFieldError: A strategy or a leg can't be read.
            RequestFailedError: A page failed; no partial list is returned.
        """
        return self._run(
            position_list(
                self._state,
                AGGREGATE_POSITIONS,
                OptionAggregatePosition,
                account_number=account_number,
                open_only=True,
            )
        )

    def get_option_historicals(
        self,
        symbol: str,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        option_type: str,
        **options: Unpack[OptionHistoricalsKeywords],
    ) -> list[OptionHistoricalBar]:
        """Read one option's price history as bars.

        The keywords are checked first, then the option is looked up as
        ``get_option_instrument_data`` does, then its history is read with one request.
        Each bar carries the symbol asked, trimmed and upper-cased. Nothing is remembered:
        every call asks Robinhood.

        SPX, NDX, VIX, RUT and XSP are accepted too, looked up on every chain the index's
        record lists; a contract two of those chains list raises ``AmbiguousOptionError``
        naming both candidates.

        Args:
            symbol: The ticker.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
            option_type: ``"call"`` or ``"put"``, in any case.
            **options: Only these keywords, each optional and compared exactly; any other
                raises ``TypeError``:

                - ``interval``: the width of each bar, default ``"hour"``; one of
                  ``"5minute"``, ``"10minute"``, ``"hour"``, ``"day"`` and ``"week"``.
                - ``span``: how far back the bars go, default ``"week"``; one of
                  ``"day"``, ``"week"``, ``"year"`` and ``"5year"``.
                - ``bounds``: the trading hours covered, default ``"regular"``; one of
                  ``"extended"``, ``"regular"`` and ``"trading"``.

        Returns:
            One bar per data point, in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: A keyword other than ``interval``, ``span`` or ``bounds``, or an
                argument of the wrong type, a ``datetime`` expiration date or a ``float``
                or ``bool`` strike included; nothing is sent.
            ValueError: An ``interval``, ``span`` or ``bounds`` outside its list, a blank
                symbol, a malformed date, a strike that isn't a finite number, or a type
                other than call or put; nothing is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain; no history is
                requested.
            OptionNotFoundError: No option matches the contract; no history is requested.
            AmbiguousOptionError: Several options match, in one chain or in two; no
                history is requested.
            UnexpectedResponseError: An answer of the lookup isn't the shape it reads.
            IncompleteResponseError: The option found has no ``id`` or no ``url``, an
                index's chain has no ``symbol``, or the history answer has no
                ``data_points`` list.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, a search result, or the history answer.
            RequestFailedError: A request failed.
        """
        return self._run(
            option_history(
                self._state, symbol, expiration_date, strike_price, option_type, **options
            )
        )


class AsyncMethods(AsyncCore):
    """The option position and price-history methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_option_positions(
        self, *, account_number: str | None = None
    ) -> list[OptionPosition]:
        """Read every option position, as ``Client.get_all_option_positions``.

        With no ``account_number`` the read covers every account; with one, that account
        only.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            The positions, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` is neither ``None`` nor a ``str``; nothing is
                sent.
            ValueError: ``account_number`` is empty, or holds anything but ASCII letters
                and digits; nothing is sent.
            UnreadableFieldError: A position can't be read.
            RequestFailedError: A page failed; no partial list is returned.
        """
        return await self._run(
            position_list(
                self._state,
                OPTION_POSITIONS,
                OptionPosition,
                account_number=account_number,
                open_only=False,
            )
        )

    @requires_login
    async def get_open_option_positions(
        self, *, account_number: str | None = None
    ) -> list[OptionPosition]:
        """Read the open option positions, as ``Client.get_open_option_positions``.

        With no ``account_number`` the read covers every account; with one, that account
        only.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            The open positions, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` is neither ``None`` nor a ``str``; nothing is
                sent.
            ValueError: ``account_number`` is empty, or holds anything but ASCII letters
                and digits; nothing is sent.
            UnreadableFieldError: A position can't be read.
            RequestFailedError: A page failed; no partial list is returned.
        """
        return await self._run(
            position_list(
                self._state,
                OPTION_POSITIONS,
                OptionPosition,
                account_number=account_number,
                open_only=True,
            )
        )

    @requires_login
    async def get_aggregate_positions(
        self, *, account_number: str | None = None
    ) -> list[OptionAggregatePosition]:
        """Read every option strategy, as ``Client.get_aggregate_positions``.

        With no ``account_number`` the read covers every account; with one, that account
        only.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            The strategies, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` is neither ``None`` nor a ``str``; nothing is
                sent.
            ValueError: ``account_number`` is empty, or holds anything but ASCII letters
                and digits; nothing is sent.
            UnreadableFieldError: A strategy or a leg can't be read.
            RequestFailedError: A page failed; no partial list is returned.
        """
        return await self._run(
            position_list(
                self._state,
                AGGREGATE_POSITIONS,
                OptionAggregatePosition,
                account_number=account_number,
                open_only=False,
            )
        )

    @requires_login
    async def get_aggregate_open_positions(
        self, *, account_number: str | None = None
    ) -> list[OptionAggregatePosition]:
        """Read the open option strategies, as ``Client.get_aggregate_open_positions``.

        With no ``account_number`` the read covers every account; with one, that account
        only.

        Args:
            account_number: The account to read, or ``None`` for every account.

        Returns:
            The open strategies, in Robinhood's order; ``[]`` when there is none.

        Raises:
            LoginRequiredError: The client isn't logged in; nothing is sent.
            TypeError: ``account_number`` is neither ``None`` nor a ``str``; nothing is
                sent.
            ValueError: ``account_number`` is empty, or holds anything but ASCII letters
                and digits; nothing is sent.
            UnreadableFieldError: A strategy or a leg can't be read.
            RequestFailedError: A page failed; no partial list is returned.
        """
        return await self._run(
            position_list(
                self._state,
                AGGREGATE_POSITIONS,
                OptionAggregatePosition,
                account_number=account_number,
                open_only=True,
            )
        )

    async def get_option_historicals(
        self,
        symbol: str,
        expiration_date: str | datetime.date,
        strike_price: Decimal | str | int,
        option_type: str,
        **options: Unpack[OptionHistoricalsKeywords],
    ) -> list[OptionHistoricalBar]:
        """Read one option's price history, as ``Client.get_option_historicals``.

        SPX, NDX, VIX, RUT and XSP are accepted too, looked up on every chain the index's
        record lists; a contract two of those chains list raises ``AmbiguousOptionError``
        naming both candidates.

        Args:
            symbol: The ticker.
            expiration_date: The expiration date, a ``datetime.date`` or a ``str`` written
                ``YYYY-MM-DD``.
            strike_price: The strike, a ``Decimal``, ``str`` or ``int``.
            option_type: ``"call"`` or ``"put"``, in any case.
            **options: Only these keywords, each optional and compared exactly; any other
                raises ``TypeError``:

                - ``interval``: the width of each bar, default ``"hour"``; one of
                  ``"5minute"``, ``"10minute"``, ``"hour"``, ``"day"`` and ``"week"``.
                - ``span``: how far back the bars go, default ``"week"``; one of
                  ``"day"``, ``"week"``, ``"year"`` and ``"5year"``.
                - ``bounds``: the trading hours covered, default ``"regular"``; one of
                  ``"extended"``, ``"regular"`` and ``"trading"``.

        Returns:
            One bar per data point, in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: A keyword other than ``interval``, ``span`` or ``bounds``, or an
                argument of the wrong type, a ``datetime`` expiration date or a ``float``
                or ``bool`` strike included; nothing is sent.
            ValueError: An ``interval``, ``span`` or ``bounds`` outside its list, a blank
                symbol, a malformed date, a strike that isn't a finite number, or a type
                other than call or put; nothing is sent.
            UnknownSymbolError: Robinhood doesn't know the symbol.
            NoTradableChainError: The symbol has no tradable chain; no history is
                requested.
            OptionNotFoundError: No option matches the contract; no history is requested.
            AmbiguousOptionError: Several options match, in one chain or in two; no
                history is requested.
            UnexpectedResponseError: An answer of the lookup isn't the shape it reads.
            IncompleteResponseError: The option found has no ``id`` or no ``url``, an
                index's chain has no ``symbol``, or the history answer has no
                ``data_points`` list.
            UnreadableFieldError: A record can't be read: the symbol's instrument, an
                index's record or chain, a search result, or the history answer.
            RequestFailedError: A request failed.
        """
        return await self._run(
            option_history(
                self._state, symbol, expiration_date, strike_price, option_type, **options
            )
        )
